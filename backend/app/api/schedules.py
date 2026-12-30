"""我的日程 API

权限模型：
- 普通学生：只能看/建/改/删自己的日程
- 班委及以上：除个人日程外，还可以批量创建（选择目标学生）、导入 Excel、管理批次
- 域外账号：没有个人日程表。只读「分配给所有人」的批次 + 自己创建/导入的批次；
  等效学生不能建/改，班委/管理员可以通过 `/external` 分配或导入（全体或指定学生）

严格约束：
- 通知默认关闭，未开启通知的日程一律不推送
- 批量导入的日程写入每个目标学生自己的日程表，不是全局表
"""

import hashlib
from datetime import date, datetime, time, timedelta, timezone
from email.utils import format_datetime as http_date, parsedate_to_datetime
from pathlib import Path
from typing import Optional

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import PlainTextResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from types import SimpleNamespace
from ..database import get_db
from ..models import Schedule, ScheduleBatch, Student, User
from ..models.schedule import (
    EDIT_SCOPES,
    REPEAT_NONE,
    REPEAT_TYPES,
    SCOPE_ALL,
    SOURCE_BATCH,
    SOURCE_PERSONAL,
)
from ..schemas.schedule import (
    AttendanceScheduleOption,
    ScheduleCheckinDefaults,
    ScheduleOccurrenceRef,
)
from ..schemas import (
    ICalTokenResponse,
    ScheduleBatchListResponse,
    ScheduleBatchResponse,
    ScheduleCreate,
    ScheduleImportConfirm,
    ScheduleImportResultResponse,
    ScheduleImportPreviewResponse,
    ScheduleReportResponse,
    ScheduleResponse,
    ScheduleUpdate,
    SemesterInfoResponse,
)
from ..services import account_name, log_operation, notify, recipients
from ..utils.links import full_url
from ..services import schedule_attendance_service as schedule_attendance
from ..services import schedule_related_service as related
from ..services import schedule_service as ss
from ..services import schedule_import_service as sis
from ..services import schedule_ical_service as sics
from .deps import (
    committee_required,
    get_current_student,
    get_current_user,
    is_admin,
    is_committee,
)

router = APIRouter(prefix="/api/schedules", tags=["日程"])

# 上传文件大小限制（20MB，同成绩导入）
_MAX_IMPORT_SIZE = 20 * 1024 * 1024
_ALLOWED_IMPORT_EXT = {".xlsx"}


# ---------- 工具函数 ----------

def _check_repeat_type(repeat_type: str) -> str:
    if repeat_type not in REPEAT_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"重复类型只能是 {' / '.join(REPEAT_TYPES)}",
        )
    return repeat_type


def _check_scope(scope: str) -> str:
    if scope not in EDIT_SCOPES:
        raise HTTPException(
            status_code=400,
            detail=f"编辑范围只能是 {' / '.join(EDIT_SCOPES)}",
        )
    return scope


def _drop_attendance_links(db, tpl, scope, instance_date, *, delete):
    """处理这条日程挂着的签到与考勤，返回真正删掉的条数

    delete=False 时只把关联行解掉（签到与考勤留着、链接照旧能用），
    不这么做就会留下一批指向不存在日程的孤儿行 —— 以前删日程正是这样漏的。
    delete=True 时连签到与考勤一起删，口径与在考勤页手动删它们一致。
    """
    from ..models import AttendanceRecord, AttendanceItem, Checkin
    from ..models.schedule import ScheduleAttendanceLink
    from ..services.checkin_service import remove_checkin

    rows = schedule_attendance.links_of(db, tpl, scope, instance_date)
    if not rows:
        return 0, []

    removed, photos = 0, []
    if delete:
        for row in rows:
            if row.checkin_id:
                checkin = db.get(Checkin, row.checkin_id)
                if checkin:
                    # 复用同一套删除逻辑：照片、结算出的考勤、关联行一并清
                    photos += remove_checkin(db, checkin)
                    removed += 1
                continue
            if row.attendance_record_id:
                record = db.get(AttendanceRecord, row.attendance_record_id)
                if record:
                    db.query(AttendanceItem).filter(
                        AttendanceItem.record_id == record.id
                    ).delete(synchronize_session=False)
                    db.delete(record)
                    removed += 1

    # 无论删不删考勤，关联行都要清掉：日程已经不在，留着就是脏数据
    for row in rows:
        db.query(ScheduleAttendanceLink).filter(
            ScheduleAttendanceLink.id == row.id
        ).delete(synchronize_session=False)
    return removed, photos


def _validate_times(start_time: datetime, end_time: datetime) -> None:
    """起止时刻必须是同一天的先后两刻。

    **模型里没有「跨天日程」这个概念**：跨天的全天事件是摊成一天一条再由前端
    合回一条（见 _all_day_times），前端表单也拦着（`start >= end` 直接不让保存）。
    所以这里也只认当天结束。

    以前只比 `end_time <= start_time`，而这两个是完整 datetime，于是
    「10-12 22:00 → 10-13 01:00」是「晚于」被放行；可 _to_instance 展开实例时
    只取 `.time()`，页面上就成了结束(01:00)早于开始(22:00)，而 iCal 那边按
    时长算是次日 01:00 —— 两边对不上。**这个状态压根不该存在**，关掉比两边各改
    一套可靠。
    """
    if end_time.date() != start_time.date():
        raise HTTPException(status_code=400, detail="日程必须当天结束（跨天请按天建多条）")
    if end_time <= start_time:
        raise HTTPException(status_code=400, detail="结束时间必须晚于开始时间")


def _validate_geo(lat: Optional[float], lng: Optional[float]) -> None:
    """地点坐标必须成对出现，且落在合法范围内。

    只填一个坐标是没有意义的脏数据：客户端拿它画不出点，而「有坐标」又会被
    当成「这个日程有地点位置」。范围也在这里判而不是 schema 的 Field —— 那边
    超范围是 422、detail 是数组，前端拿不到能直接显示的中文（同本模块其它校验）。

    坐标系是 GCJ-02（与签到一致，见 frontend/src/utils/geolocation.js 的说明）。
    这里不校验地球曲率之类的东西，-90..90 / -180..180 之外的一定是错的。
    """
    if lat is None and lng is None:
        return
    if lat is None or lng is None:
        raise HTTPException(status_code=400, detail="经纬度要一起填，只填一个不算有效坐标")
    if not (-90 <= lat <= 90) or not (-180 <= lng <= 180):
        raise HTTPException(status_code=400, detail="经纬度超出合法范围")


def _all_day_times(day: date) -> tuple[datetime, datetime]:
    """全天事件的起止时刻：当天 00:00 到 23:59 —— 全天就是不带时刻

    库里现有的全天事件（导入进来的）就是这个形状，iCal 导出也是按 DATE 给的。
    """
    return datetime.combine(day, time(0, 0)), datetime.combine(day, time(23, 59))


# 一条跨天全天事件最多摊几天。和前端表单的上限（Schedule.vue 的 31 天）对齐：
# 那边超了就拦，这边同口径兜住直接调接口的路径
MAX_ALL_DAY_DAYS = 31


def _all_day_days(start_time: datetime, end_time: datetime) -> list[date]:
    """全天事件覆盖哪些日子 —— 跨天就是好几天，一天一条

    **模型里没有「跨天日程」这个概念**：一条记录只属于一天（_to_instance 只取
    日期）。所以一条跨天的全天事件在库里就是一天一条，页面上那根连着的条是
    前端按相邻同标题合出来的（Schedule.vue 的 allDayBars），导入的合并单元格
    也是这么摊平的（schedule_import_service）。

    这里只按日期取，不看时刻：全天事件的 00:00 / 23:59 只是一个占位，
    10-05 08:00 → 10-07 09:00 一样是「5 号到 7 号，三天」。
    """
    first, last = start_time.date(), end_time.date()
    if last < first:
        # 结束早于开始：全新事件里是用户填反了，直接拒，别兜成一条
        raise HTTPException(status_code=400, detail="结束日期不能早于开始日期")
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    if len(days) > MAX_ALL_DAY_DAYS:
        raise HTTPException(
            status_code=400,
            detail=f"全天事件一次最多 {MAX_ALL_DAY_DAYS} 天",
        )
    return days


# ---------- 个人日程查询 ----------

@router.get("", response_model=list[ScheduleResponse])
def list_schedules(
    start_date: date = Query(..., description="开始日期"),
    end_date: date = Query(..., description="结束日期"),
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    """查询当前学生在指定日期范围内的日程（已展开重复日程）"""
    if end_date < start_date:
        raise HTTPException(status_code=400, detail="结束日期不能早于开始日期")
    # 限制最多查询 3 个月，防止一次拉太多
    if (end_date - start_date).days > 92:
        raise HTTPException(status_code=400, detail="查询范围不能超过 92 天")

    instances = ss.list_by_range(db, student.id, start_date, end_date)
    return instances


@router.get("/search", response_model=list[ScheduleResponse])
def search_schedules(
    keyword: str = Query("", description="日程名称关键词"),
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    """按名称搜自己的日程，每条日程只回一行（重复日程取离今天最近的一次）

    页面上把它放在弹窗里：同名日程可能有很多条，得让用户按日期自己挑。
    空关键词返回空列表，不整屏拉全班日程。
    """
    return ss.search_by_title(db, student.id, keyword)


# ---------- 以学生视角查看（班委及以上，只读） ----------

def _view_target(db: Session, student_id: int) -> Student:
    student = db.query(Student).filter(Student.id == student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="学生不存在")
    return student


@router.get("/view/{student_id}", response_model=list[ScheduleResponse])
def view_student_schedules(
    student_id: int,
    start_date: date = Query(...),
    end_date: date = Query(...),
    _: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    _view_target(db, student_id)
    if end_date < start_date:
        raise HTTPException(status_code=400, detail="结束日期不能早于开始日期")
    if (end_date - start_date).days > 92:
        raise HTTPException(status_code=400, detail="查询范围不能超过 92 天")
    return ss.list_by_range(db, student_id, start_date, end_date)


@router.get("/view/{student_id}/search", response_model=list[ScheduleResponse])
def search_view_student(
    student_id: int,
    keyword: str = Query(""),
    _: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    _view_target(db, student_id)
    return ss.search_by_title(db, student_id, keyword)


def _check_report_range(start_date: date, end_date: date) -> None:
    if end_date < start_date:
        raise HTTPException(status_code=400, detail="结束日期不能早于开始日期")
    if (end_date - start_date).days > 366:
        raise HTTPException(status_code=400, detail="统计周期不能超过一年")


@router.get("/report", response_model=ScheduleReportResponse)
def get_my_report(
    start_date: date = Query(...),
    end_date: date = Query(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _check_report_range(start_date, end_date)
    student = db.query(Student).filter(Student.student_no == user.student_no).first()
    if not student:
        raise HTTPException(status_code=403, detail="域外账号没有个人日程报告")
    return ss.student_report(db, student, start_date, end_date)


@router.get("/view/{student_id}/report", response_model=ScheduleReportResponse)
def get_student_report(
    student_id: int,
    start_date: date = Query(...),
    end_date: date = Query(...),
    _: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    _check_report_range(start_date, end_date)
    student = _view_target(db, student_id)
    return ss.student_report(db, student, start_date, end_date)


@router.get("/view/{student_id}/semester", response_model=SemesterInfoResponse)
def view_student_semester(
    student_id: int,
    _: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    _view_target(db, student_id)
    return {
        "periods": [
            {
                "week_start": period.week_start,
                "first_day": period.first_day,
                "last_day": period.last_day,
            }
            for period in ss.list_semester_periods(db, student_id)
        ]
    }


@router.get("/semester", response_model=SemesterInfoResponse)
def get_semester_info(
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    """各学期的周次范围 —— 页面上的「第几周」只在范围内编号

    课表导入时在每条日程上写下 week_start（第 1 周的周一，由导入时确认的周次锚点
    推算），同一份课表的所有日程共用它；而这份课表**实际覆盖到**的第一天和最后一天
    就圈出了区间。所以按 week_start 分组、取每组覆盖范围的上下界，就得到一个个区间。

    **基准和覆盖范围是两回事**：导入一份只含「第 8–10 周」的补课表时，锚点推出的
    第 1 周在 7 周之前，但这份表只管第 8–10 周 —— 区间收在覆盖范围内，别把没覆盖到
    的周算成自己的周次，不然会和别的导入批次的编号打架。

    **为什么要带上界**：以前只给一个基准不给范围，页面按「距基准几周」一直往下算，
    课表只有 16 周，翻到次年 5 月却显示「第 35 周」。区间外现在一律不编号。

    **为什么是列表**：下学期再导入一份新课表，表名又从「第1周」开始 —— 那本就是
    另一个区间、另一个「第 1 周」。多个第一周是对的。

    区间在老数据上按现有日程的跨度兜一个，一条日程都没有时为空列表（前端就不显示
    周次）。这套口径日程展开那边（单双周判断）也在用，见
    schedule_service.list_semester_periods。
    """
    return {
        "periods": [
            {
                "week_start": p.week_start,
                "first_day": p.first_day,
                "last_day": p.last_day,
            }
            for p in ss.list_semester_periods(db, student.id)
        ]
    }


# ---------- 域外账号：只读共享日程 / 有权限时分配 ----------
#
# 域外账号没有 Student 行，因此：
#   · 看：只显示「分配给所有人」的批次 + 自己创建的批次（按原始日程去重展开）；
#   · 写：等效学生（role=student）一律不给；班委/管理员可以**分配**新日程或
#     导入课表，下发对象可选全体或指定学生（他们没有自己的日程表，没有「仅自己」）。

def _require_external(user: User) -> None:
    if not user.is_external:
        raise HTTPException(
            status_code=403,
            detail="这个入口只给域外账号使用；学生账号走 /api/schedules",
        )


@router.get("/external", response_model=list[ScheduleResponse])
def list_external_schedules(
    start_date: date = Query(..., description="开始日期"),
    end_date: date = Query(..., description="结束日期"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _require_external(user)
    if end_date < start_date:
        raise HTTPException(status_code=400, detail="结束日期不能早于开始日期")
    if (end_date - start_date).days > 92:
        raise HTTPException(status_code=400, detail="查询范围不能超过 92 天")
    return ss.list_external_by_range(db, user, start_date, end_date)


@router.get("/external/search", response_model=list[ScheduleResponse])
def search_external_schedules(
    keyword: str = Query("", description="日程名称关键词"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _require_external(user)
    return ss.search_external_by_title(db, user, keyword)


@router.get("/external/semester", response_model=SemesterInfoResponse)
def get_external_semester_info(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _require_external(user)
    return {
        "periods": [
            {
                "week_start": period.week_start,
                "first_day": period.first_day,
                "last_day": period.last_day,
            }
            for period in ss.list_external_periods(db, user)
        ]
    }


@router.post("/external", response_model=ScheduleResponse)
def create_external_schedule(
    data: ScheduleCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """域外账号分配一条日程（全体学生或指定学生）

    **没有「仅自己」这一档**：域外账号没有自己的日程表。下发对象可以是全体，
    也可以是部分学生；建完之后靠批次的 operator_user_id 在只读日历里看见
    自己发的这条（发全体的则所有域外账号都能看到）。
    等效学生的域外账号直接 403 —— 他们只能看，不能建。
    """
    _require_external(user)
    if not is_committee(user):
        raise HTTPException(
            status_code=403,
            detail="当前权限只能查看日程，不能创建（需要班委及以上）",
        )

    _check_repeat_type(data.repeat_type)
    _validate_geo(data.lat, data.lng)
    if data.repeat_type != REPEAT_NONE and not data.repeat_end_date:
        raise HTTPException(status_code=400, detail="重复日程必须设置结束日期")
    if not data.all_day:
        _validate_times(data.start_time, data.end_time)

    related.validate_items(db, [item.model_dump() for item in data.related_items], user)
    sched_data = data.model_dump(
        exclude={
            "target_all", "target_student_ids", "share_from",
            "with_checkin", "checkin",
        }
    )
    # 老调用点 / 只传标题的脚本不带 target_*：保持原来的「全体学生」；
    # 明确传了指定名单才走部分分配
    target_all = bool(data.target_all) or not data.target_student_ids
    target_ids = _resolve_target_students(
        db, user, target_all, data.target_student_ids
    )
    if not target_ids:
        raise HTTPException(status_code=400, detail="请至少选择一位学生")

    batch = ss.create_batch(
        db,
        operator_id=0,  # 域外账号没有 Student.id；真正的操作人记在 operator_user_id
        operator_name=account_name(db, user),
        batch_name=data.title or "批量日程",
        schedules_data=[sched_data],
        target_student_ids=target_ids,
        target_all=target_all,
        operator_user_id=user.id,
    )
    db.commit()
    log_operation(
        db, user,
        f"域外账号分配日程「{data.title}」，共 {len(target_ids)} 人",
    )
    tpl = (
        db.query(Schedule)
        .filter(Schedule.source_batch_id == batch.id)
        .order_by(Schedule.id)
        .first()
    )
    if not tpl:  # 理论上到不了：target_ids 非空，create_batch 至少建一条
        raise HTTPException(status_code=500, detail="日程创建失败，请重试")
    return ss._to_instance(tpl, tpl.start_time.date(), len(target_ids))


@router.get("/item/{schedule_id}", response_model=ScheduleResponse)
def get_schedule(
    schedule_id: int,
    instance_date: date = Query(..., description="实例日期（重复日程用）"),
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    """获取单条日程详情"""
    tpl = ss.get_template(db, schedule_id, student.id)
    if not tpl:
        raise HTTPException(status_code=404, detail="日程不存在")
    # share_count 得自己算一遍：_to_instance 的默认值是 1，漏算的话这条日程
    # 在详情里永远显示成「只有自己」，拿着它去编辑就没有「改谁的表」这一档
    counts = ss.share_counts(db, [tpl], student.id)
    return ss._to_instance(tpl, instance_date, counts.get(tpl.source_series_id, 1))


@router.get("/item/{schedule_id}/attendance-links", summary="这条日程关联的签到与考勤")
def schedule_attendance_links(
    schedule_id: int,
    scope: str = Query(SCOPE_ALL, description="删除范围：single/forward/all"),
    instance_date: date = Query(..., description="实例日期"),
    student: Student = Depends(get_current_student),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """删除日程前先问一声：这场还挂着哪些签到和考勤

    只给操作人自己的那条日程算，别人的表与他无关。
    """
    tpl = ss.get_template(db, schedule_id, student.id)
    if not tpl:
        raise HTTPException(status_code=404, detail="日程不存在")
    return schedule_attendance.linked_objects(
        db, tpl, _check_scope(scope), instance_date
    )


@router.get("/attendance-options", response_model=list[AttendanceScheduleOption], summary="创建考勤时可选的日程实例及参与范围")
def attendance_options(
    day: date = Query(..., description="选择日程发生日期"),
    user: User = Depends(committee_required), db: Session = Depends(get_db),
):
    return schedule_attendance.options(db, user, day)


@router.get("/related/options", summary="可关联的现有内容")
def related_options(
    kind: str = Query(...),
    keyword: str = Query("", max_length=200),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return related.search_items(db, kind, keyword, user)


@router.get("/item/{schedule_id}/related", summary="日程关联内容及我的进度")
def schedule_related(
    schedule_id: int,
    instance_date: Optional[date] = Query(None, description="具体日程日期，用于展示本场关联考勤"),
    view_student_id: Optional[int] = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tpl = db.get(Schedule, schedule_id)
    student = db.query(Student).filter(Student.student_no == user.student_no).first()
    allowed = bool(tpl and student and tpl.student_id == student.id)
    if tpl and view_student_id is not None and is_committee(user):
        allowed = tpl.student_id == view_student_id
    if tpl and user.is_external:
        batch = db.get(ScheduleBatch, tpl.source_batch_id) if tpl.source_batch_id else None
        allowed = bool(batch and (batch.target_all or batch.operator_user_id == user.id))
    if not allowed:
        raise HTTPException(404, "日程不存在")
    # 即使班委在查看别人的日历，关联内容仍按当前账号权限下发。
    refs = list(tpl.related_items or [])
    existing = {(item["kind"], item["id"]) for item in refs}
    refs.extend(item for item in schedule_attendance.refs(db, tpl, instance_date) if (item["kind"], item["id"]) not in existing)
    items = related.resolve_items(db, refs, user)
    if instance_date is not None:
        event = schedule_attendance.resolve(db, user, SimpleNamespace(schedule_id=tpl.id, instance_date=instance_date))
        schedule_nos = set(event['target_student_nos'])
    else:
        group = Schedule.source_series_id == tpl.source_series_id if tpl.source_series_id else Schedule.id == tpl.id
        schedule_nos = {no for (no,) in db.query(Student.student_no).join(
            Schedule, Schedule.student_id == Student.id).filter(group).distinct()}
    related.mark_scope_differences(db, items, schedule_nos)
    return items


# ---------- 新建日程 ----------

@router.post("", response_model=ScheduleResponse)
def create_schedule(
    data: ScheduleCreate,
    request: Request,
    background: BackgroundTasks,
    student: Student = Depends(get_current_student),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """新建日程

    普通学生：只能创建自己的日程（target_* 字段被忽略）
    班委及以上：可通过 target_all / target_student_ids 批量创建
    """
    _check_repeat_type(data.repeat_type)
    _validate_geo(data.lat, data.lng)
    # 重复日程依赖 repeat_end_date 展开，缺了会在展开/删除时静默出错，强制必填。
    # 前端表单已拦一道，这里兜底挡掉直接调接口的路径。
    if data.repeat_type != REPEAT_NONE and not data.repeat_end_date:
        raise HTTPException(status_code=400, detail="重复日程必须设置结束日期")

    related.validate_items(db, [item.model_dump() for item in data.related_items], user)
    sched_data = data.model_dump(
        exclude={"target_all", "target_student_ids", "share_from"}
    )
    if sched_data["all_day"]:
        # 全天事件不带时刻：表单里没有时间框，这里兜的是直接调接口的路径。
        # 传进来的跨度就是**日期范围**，跨天也认 —— 落成一天一条（见 _all_day_days）。
        # 以前是把两头都压到起始日、结束日期直接丢掉，调用方以为建了 3 天、
        # 库里只有 1 天，还一声不响。
        days = _all_day_days(sched_data["start_time"], sched_data["end_time"])
        sched_data_list = [
            {
                **sched_data,
                "start_time": datetime.combine(day, time(0, 0)),
                "end_time": datetime.combine(day, time(23, 59)),
            }
            for day in days
        ]
    else:
        _validate_times(data.start_time, data.end_time)
        sched_data_list = [sched_data]

    # 沿用分组：编辑全天事件时补出来的那几天要发给原来那批人（见 _share_targets）
    share_ids = _share_targets(db, student, data.share_from) if is_committee(user) else []

    if not is_committee(user) or (
        not data.target_all and not data.target_student_ids and not share_ids
    ):
        # 普通学生，或班委选择「仅自己」
        tpls = [
            ss.create_schedule(
                db, student_id=student.id, data=item,
                source_type=SOURCE_PERSONAL, created_by=student.id,
            )
            for item in sched_data_list
        ]
        db.commit()
        for tpl in tpls:
            db.refresh(tpl)
        log_operation(db, user, f"新建日程：{data.title}")
        # 返回第一天那条：跨天的全天事件库里是好几条，这个接口对外仍是一「条」
        first = tpls[0]
        result = ss._to_instance(first, first.start_time.date())
        return _maybe_companion_checkin(
            db, request, background, user, data, result, [student.id]
        )

    # 班委批量创建
    if share_ids:
        target_ids = share_ids
    else:
        target_ids = _resolve_target_students(
            db, user, data.target_all, data.target_student_ids
        )
        if not target_ids:
            raise HTTPException(status_code=400, detail="目标学生不能为空")

    # 确保操作人自己也在目标里（班委创建的日程自己也应该能看到）
    if student.id not in target_ids:
        target_ids = [student.id] + target_ids

    batch = ss.create_batch(
        db,
        operator_id=student.id,
        operator_name=student.name,
        batch_name=data.title or "批量日程",
        schedules_data=sched_data_list,
        target_student_ids=target_ids,
        target_all=bool(data.target_all),
        operator_user_id=user.id,
    )
    db.commit()

    log_operation(
        db, user,
        f"批量创建日程「{data.title}」，共 {len(target_ids)} 人",
    )

    # 返回操作人自己的那条。跨天的全天事件在这个批次里是一天一条，
    # 按 id 正序取第一天 —— 反序会取到最后一天，前端拿它当「刚建的那条」就错位了
    tpl = (
        db.query(Schedule)
        .filter(
            Schedule.student_id == student.id,
            Schedule.source_batch_id == batch.id,
        )
        .order_by(Schedule.id.asc())
        .first()
    )
    if tpl:
        # 刚给这几个人各建了一条，人数就是学生数（target_ids 已去重）
        result = ss._to_instance(tpl, tpl.start_time.date(), len(target_ids))
        return _maybe_companion_checkin(
            db, request, background, user, data, result, target_ids
        )
    # 极端情况：操作人那条没找到（不应该发生），返回第一条数据
    return {
        "id": 0,
        "template_id": 0,
        "title": data.title,
        "location": data.get("location", ""),
        "lat": data.lat,
        "lng": data.lng,
        "description": data.get("description", ""),
        "start_time": data.start_time,
        "end_time": data.end_time,
        "all_day": data.get("all_day", False),
        "repeat_type": data.repeat_type,
        "repeat_end_date": data.repeat_end_date,
        "notify_enabled": data.notify_enabled,
        "notify_minutes_before": data.notify_minutes_before,
        "source_type": SOURCE_BATCH,
        "source_batch_id": batch.id,
        "instance_date": data.start_time.date(),
    }


def _maybe_companion_checkin(
    db, request, background, user, data, result, target_ids
):
    """按请求在日程建成之后补一场配套签到

    范围直接取刚建出来的那批学生，所以和日程一致；其余项走
    ScheduleCheckinDefaults 的默认值，前端要改就从那里传。

    签到没建成（比如日程开始时间在过去）不让整个请求失败：日程已经落库了，
    把它当成「日程建成、签到没建成」返回，前端照实提示一句。
    """
    if not data.with_checkin:
        return result
    # 全天日程没有具体时刻，卡不出「开始前十分钟」，也就没有签到的意义
    if data.all_day:
        result["checkin"] = {"id": 0, "code": "", "link": "", "error": "全天日程不能建配套签到"}
        return result
    if not is_committee(user) or not target_ids:
        return result

    from .checkins import create_checkin
    from ..schemas.checkin import CheckinCreate, CheckinLocationIn

    conf = data.checkin or ScheduleCheckinDefaults()
    nos = [
        no
        for (no,) in db.query(Student.student_no)
        .filter(Student.id.in_(target_ids))
        .order_by(Student.student_no)
    ]
    if not nos:
        result["checkin"] = {"id": 0, "code": "", "link": "", "error": "范围内没有学生"}
        return result

    start_at = conf.start_at or (data.start_time - timedelta(minutes=10))
    payload = CheckinCreate(
        schedule=ScheduleOccurrenceRef(
            schedule_id=result["id"], instance_date=result["instance_date"]
        ),
        mode=conf.mode,
        qr_interval=conf.qr_interval,
        title=(conf.title.strip() or data.title)[:100],
        remark=conf.remark,
        targets=nos,
        start_at=start_at,
        end_at=conf.end_at or data.start_time,
        grace_minutes=conf.grace_minutes,
        late_minutes=conf.late_minutes,
        require_photo=conf.require_photo,
        camera_only=conf.camera_only,
        notify_on_start=conf.notify_on_start,
        location=(
            CheckinLocationIn(**conf.location.model_dump())
            if conf.location
            else None
        ),
    )
    try:
        detail = create_checkin(
            data=payload, request=request, background=background, user=user, db=db
        )
    except HTTPException as e:
        result["checkin"] = {
            "id": 0, "code": "", "link": "", "error": str(e.detail),
        }
        return result
    # create_checkin 返回的是 CheckinDetailResponse（pydantic 对象），按属性取
    result["checkin"] = {
        "id": detail.id, "code": detail.code,
        "link": detail.link or "", "error": "",
    }
    return result


def _resolve_target_students(
    db: Session, user: User, target_all: bool, target_ids: list[int],
) -> list[int]:
    """解析目标学生列表（班委权限）"""
    if target_all:
        students = db.query(Student).all()
        return [s.id for s in students]
    # 指定学生：校验 ID 都存在
    if not target_ids:
        return []
    students = db.query(Student).filter(Student.id.in_(target_ids)).all()
    return [s.id for s in students]


def _share_targets(db: Session, student: Student, share_from: Optional[int]) -> list[int]:
    """按已有的某条日程，取「当初发给的那批人」的学生 ID（沿用分组）

    给「编辑全天事件时新增的天数」用：那条日程原本发给谁，新的一天就发给谁，
    不用把学生名单再传一遍。

    只有这条原始日程确实是本人分配出去的才认 —— 不然传一个别人的日程 ID
    就能把日程塞进一堆无关学生的表里。不是自己的就返回空，调用方会退回「仅自己」。
    """
    if not share_from:
        return []
    src = ss.get_template(db, share_from, student.id)
    if not src or not ss.can_share(src, student.id):
        return []
    # 自己那份（src）+ 其他学生的副本。**按学生去重**：同一个学生在分组里可能
    # 不止一行（他自己「本次及以后」拆过就成了两条），不去重的话 create_batch
    # 会在他的表里建出两条一模一样的日程，页面上同一天叠两个
    ids = [src.student_id] + [c.student_id for c in ss._share_copies(db, src)]
    return list(dict.fromkeys(ids))


# ---------- 编辑日程 ----------

def _check_share(tpl: Schedule, student_id: int) -> None:
    """下发的资格校验：只有把这条日程分配出去的人，才能改到别人的表里

    个人日程（没有批次）上带 share 是无副作用的 no-op，直接放行 —— 前端本来
    也不会对它们显示这一档。

    不静默降级成「只改自己那份」：用户勾了「所有人的」却只改了自己的，
    界面上看不出任何异常，比直接报错危险得多。
    """
    if tpl.source_batch_id and not ss.can_share(tpl, student_id):
        raise HTTPException(
            status_code=403, detail="这条日程不是你分配的，改不了其他人的表"
        )


@router.put("/item/{schedule_id}", response_model=ScheduleResponse)
def update_schedule(
    schedule_id: int,
    data: ScheduleUpdate,
    instance_date: date = Query(..., description="要编辑的实例日期"),
    share: bool = Query(False, description="是否一并改掉其他学生的表（仅限分配者）"),
    student: Student = Depends(get_current_student),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """编辑日程

    scope 参数控制编辑范围：
    - single：仅本次
    - forward：本次及以后
    - all：全部（默认）

    share 为真时，同一条原始日程在其他学生表里的副本一起改（见 schedule_service）。
    放 query 而不是 body：下面 update_data 会把 body 里所有非 scope 字段当业务
    字段写进模型，混一个控制参数进去早晚要出事。
    """
    tpl = ss.get_template(db, schedule_id, student.id)
    if not tpl:
        raise HTTPException(status_code=404, detail="日程不存在")

    scope = _check_scope(data.scope)
    if share:
        _check_share(tpl, student.id)

    # 只能编辑自己创建的批量日程的全部 —— 或者说，批量来的日程不允许学生自己改？
    # 需求里没说不能改学生自己的批量日程。学生可以自己改被分配的日程。
    # 但批量的「全部修改」应该只有班委能做（通过批次管理）。
    # 这里允许学生改自己的那份，包括 scope=all（只改自己的模板）

    update_data = data.model_dump(exclude={"scope"}, exclude_unset=True)
    related.validate_items(db, update_data.get("related_items"), user, tpl.related_items)

    # 坐标校验看「改完之后」那一对：只传了一个（或另一个显式传 null）时，
    # 另一个取库里现在的 —— None 一律表示「不改」，和 service 层的写入口径一致。
    # 前端表单是整份提交的，常会把没填的 lat/lng 一起带成 null
    _validate_geo(
        update_data["lat"] if update_data.get("lat") is not None else tpl.lat,
        update_data["lng"] if update_data.get("lng") is not None else tpl.lng,
    )

    # 如果改了 repeat_type，校验；改成重复类型还必须带结束日期
    if "repeat_type" in update_data and update_data["repeat_type"] is not None:
        _check_repeat_type(update_data["repeat_type"])
        if update_data["repeat_type"] != REPEAT_NONE and not update_data.get("repeat_end_date"):
            raise HTTPException(status_code=400, detail="重复日程必须设置结束日期")

    if update_data.get("all_day"):
        # 全天事件不给时刻（同新建）。日期取这次传的，没传就用库里那条的 ——
        # 从「普通日程」改成「全天」时前端会连着日期一起传
        start = update_data.get("start_time") or tpl.start_time
        end = update_data.get("end_time") or tpl.end_time
        if start.date() != end.date():
            # 编辑接口动的是**一条**记录，它只属于一天 —— 拿一个跨天范围进来，
            # 没法说清「改哪几天、多出来的几天算谁的」。以前是把两头压到起始日、
            # 结束日期悄悄丢掉，调用方以为把范围改大了。现在直接说清楚。
            raise HTTPException(
                status_code=400,
                detail="全天日程一次只能改一天；要跨多天请按天各提交一条（或新建）",
            )
        update_data["start_time"], update_data["end_time"] = _all_day_times(
            start.date()
        )
    elif "start_time" in update_data or "end_time" in update_data:
        # 校验的是「改完之后」的那一对时刻：只传了其中一个时，另一个取库里现在的
        # （None 表示不改，和 _apply_update_to_dict 的口径一致）。
        # 以前要求两个都传才校验，于是光把 end_time 挪到次日就能绕过去
        _validate_times(
            update_data.get("start_time") or tpl.start_time,
            update_data.get("end_time") or tpl.end_time,
        )

    # 点中那一行现在的样子，先记下来：scope=single 会把本次拆成一条新记录，
    # 原记录被截断、只剩一次发生时还会被删掉
    clicked = ss._to_instance(tpl, instance_date)

    if share:
        count = ss.update_shared(db, tpl, update_data, scope, instance_date)
    else:
        count = ss.update_schedule(
            db, schedule_id, student.id, update_data, scope, instance_date
        )
    if count == 0:
        raise HTTPException(status_code=404, detail="日程不存在")

    db.commit()
    log_operation(db, user, f"编辑日程：{clicked['title']}（{scope}{'，含他人' if share else ''}）")

    # 响应按 id 报点中的那一行。原来这里是「按标题反查最近更新的那条」，
    # 改名的场景下必然找错（新标题在新记录上，按旧标题找回来的是别的东西），
    # 标题相同的日程多的是，找回来的行可能跟这次编辑毫无关系。前端不看这个响应
    # （保存后自己重新拉列表），但别再回一句假话
    row = db.query(Schedule).filter(Schedule.id == schedule_id).first()
    if row is None:
        # 原行已经被拆没了（只剩一次发生的重复日程改成「仅本次」）：本次落在新建
        # 的那条独立日程上，没有现成的行可回，就把提交上来的字段套在点中的实例上
        # 报回去；拆出来的这条按 service 的约定是不重复的，跟着写上
        echo = ss._apply_update_to_dict(clicked, update_data)
        echo["repeat_type"] = REPEAT_NONE
        echo["repeat_end_date"] = None
        return echo
    counts = ss.share_counts(db, [row], student.id)
    return ss._to_instance(row, instance_date, counts.get(row.source_series_id, 1))


# ---------- 删除日程 ----------

@router.delete("/item/{schedule_id}")
def delete_schedule(
    schedule_id: int,
    scope: str = Query(SCOPE_ALL, description="删除范围：single/forward/all"),
    instance_date: date = Query(..., description="实例日期"),
    share: bool = Query(False, description="是否一并从其他学生的表里删掉（仅限分配者）"),
    delete_attendance: bool = Query(
        False, description="是否连带删除这场日程关联的签到与考勤"
    ),
    student: Student = Depends(get_current_student),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """删除日程

    share 为真时，同一条原始日程在其他学生表里的副本一起删。
    delete_attendance 为真时，把这场挂着的签到与考勤一并删掉；为假则只解开关联，
    那些签到与考勤照旧存在、链接照旧能用。
    """
    tpl = ss.get_template(db, schedule_id, student.id)
    if not tpl:
        raise HTTPException(status_code=404, detail="日程不存在")

    scope = _check_scope(scope)
    if share:
        _check_share(tpl, student.id)

    title = tpl.title

    # 关联行要在删日程之前取出来：日程没了，这些行就再也对不上了
    removed, photos = _drop_attendance_links(
        db, tpl, scope, instance_date, delete=delete_attendance
    )

    if share:
        count = ss.delete_shared(db, tpl, scope, instance_date)
    else:
        count = ss.delete_schedule(db, schedule_id, student.id, scope, instance_date)
    if count == 0:
        raise HTTPException(status_code=404, detail="日程不存在")

    ss.prune_empty_batches(db)
    db.commit()
    log_operation(
        db, user,
        f"删除日程：{title}（{scope}{'，含他人' if share else ''}"
        + (f"，连带 {removed} 条考勤" if removed else "") + "）",
    )
    # 事务成了再删照片，回滚时文件还在
    if photos:
        from ..services.checkin_service import remove_photos
        remove_photos(photos)
    return {"ok": True, "deleted": count, "attendance_removed": removed}


# ---------- 导入预览（班委） ----------

@router.post("/import/preview", response_model=ScheduleImportPreviewResponse)
async def import_preview(
    file: UploadFile = File(...),
    anchor_monday: Optional[date] = Form(
        None, description="周次锚点：文件里最小周次那一周的周一",
    ),
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """上传日程 Excel 并预览解析结果（班委及以上）

    anchor_monday 不给就先按表头日期猜一个建议值返回（响应里带回来）；页面让用户
    确认或改过之后，带上来再解析一次，所有日期都以它为准。
    """
    # 校验扩展名
    filename = file.filename or ""
    ext = Path(filename).suffix.lower()
    if ext not in _ALLOWED_IMPORT_EXT:
        raise HTTPException(
            status_code=400,
            detail=f"仅支持 {', '.join(sorted(_ALLOWED_IMPORT_EXT))} 格式",
        )

    # 读取文件内容（限制大小）
    content = await file.read()
    if len(content) > _MAX_IMPORT_SIZE:
        raise HTTPException(status_code=400, detail="文件不能超过 20MB")

    items, warnings, meta = sis.parse_schedule_excel(content, anchor_monday)
    token = sis.save_preview(items, warnings, meta)

    return {
        "token": token,
        "week_count": meta["week_count"],
        "week_first": meta["week_first"],
        "week_last": meta["week_last"],
        "anchor_monday": meta["anchor_monday"],
        "schedule_count": sum(1 for it in items if not it.get("all_day")),
        "all_day_count": sum(1 for it in items if it.get("all_day")),
        "items": items,
        "warnings": warnings,
    }


# ---------- 导入确认（班委） ----------

@router.post("/import", response_model=ScheduleImportResultResponse)
def import_confirm(
    data: ScheduleImportConfirm,
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """确认导入日程（班委及以上）"""
    preview = sis.load_preview(data.token)
    if not preview:
        raise HTTPException(
            status_code=400, detail="预览已过期或不存在，请重新上传",
        )

    items = preview["items"]
    if not items:
        raise HTTPException(status_code=400, detail="没有可导入的日程")

    # 筛选选中的
    if data.selected_indices:
        selected = [items[i] for i in data.selected_indices if 0 <= i < len(items)]
    else:
        selected = list(items)

    if not selected:
        raise HTTPException(status_code=400, detail="请至少选择一条日程")

    # 解析目标学生
    target_ids = _resolve_target_students(db, user, data.target_all, data.target_student_ids)
    if not target_ids:
        raise HTTPException(status_code=400, detail="请选择目标学生")

    # 转换成 create 需要的格式
    schedules_data = []
    for item in selected:
        # 把 start_time / end_time（HH:MM 字符串）+ start_date 组合成 datetime
        start_date = item.get("start_date")
        if not start_date:
            continue
        start_dt = datetime.combine(start_date, _parse_time_str(item["start_time"]))
        end_dt = datetime.combine(start_date, _parse_time_str(item["end_time"]))

        schedules_data.append({
            "title": item["title"],
            "event_type": item.get("event_type", ""),
            "location": item.get("location", ""),
            "description": item.get("description", ""),
            "start_time": start_dt,
            "end_time": end_dt,
            "all_day": item.get("all_day", False),
            "repeat_type": item.get("repeat_type", "none"),
            "repeat_end_date": item.get("repeat_end_date"),
            "notify_enabled": item.get("notify_enabled", False),
            "notify_minutes_before": item.get("notify_minutes_before", 10),
            # 学期第 1 周的周一（由表名折算）。存下来有两个用处：单双周判断
            # 有个真实基准，页面上的「第几周」也不用再自己估
            "week_start": item.get("week_start"),
        })

    if not schedules_data:
        raise HTTPException(status_code=400, detail="没有有效的日程可导入")

    # 域外账号没有 Student 行：operator_id 记 0，真正的操作人靠 operator_user_id；
    # 在册班委仍按原来的 Student 快照记录，两边行为不变
    student = db.query(Student).filter(Student.student_no == user.student_no).first()
    batch = ss.create_batch(
        db,
        operator_id=student.id if student else 0,
        operator_name=account_name(db, user),
        batch_name=data.batch_name or "导入日程",
        schedules_data=schedules_data,
        target_student_ids=target_ids,
        target_all=bool(data.target_all),
        operator_user_id=user.id,
    )
    db.commit()

    # 清掉预览缓存
    sis.drop_preview(data.token)

    log_operation(
        db, user,
        f"导入日程「{batch.name}」：{len(schedules_data)} 条 × {len(target_ids)} 人 = {len(schedules_data) * len(target_ids)} 条",
    )

    return {
        "batch_id": batch.id,
        "batch_name": batch.name,
        "target_count": len(target_ids),
        "schedule_per_student": len(schedules_data),
        "total_created": len(schedules_data) * len(target_ids),
        "warnings": preview.get("warnings", []),
    }


def _parse_time_str(s: str) -> datetime.time:
    """把 HH:MM 字符串解析成 time 对象"""
    h, m = map(int, s.split(":"))
    return time(h, m)


# ---------- 批次管理（班委） ----------

@router.get("/batches", response_model=ScheduleBatchListResponse)
def list_batches(
    all_batches: bool = Query(
        False, alias="all", description="管理员查看全站批次（系统管理用）"
    ),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """查看批次（分页）：默认只看自己的；管理员可传 all=true 看全站"""
    if all_batches and not is_admin(user):
        raise HTTPException(status_code=403, detail="只有管理员可以查看全部批次")
    student = db.query(Student).filter(Student.student_no == user.student_no).first()
    ss.prune_empty_batches(db)
    db.commit()
    batches, total = ss.list_batches(
        db,
        student.id if student else 0,
        user.id,
        page=page,
        page_size=page_size,
        all_batches=all_batches,
    )
    return {"total": total, "items": batches}


@router.delete("/batches/{batch_id}")
def delete_batch(
    batch_id: int,
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """撤销整个导入/分配批次（删除该批次下所有日程，域外账号也可用）"""
    batch = db.query(ScheduleBatch).filter(ScheduleBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="批次不存在")
    student = db.query(Student).filter(Student.student_no == user.student_no).first()
    operator_id = student.id if student else 0
    admin = is_admin(user)
    if not admin and not ss.can_manage_batch(batch, operator_id, user.id):
        raise HTTPException(status_code=403, detail="只能撤销自己创建的批次")

    count = ss.delete_batch(
        db, batch_id, operator_id, user.id, allow_any=admin
    )
    db.commit()
    log_operation(db, user, f"撤销日程批次：{batch.name}（{count} 条）")
    return {"ok": True, "deleted": count}


# ---------- iCal 订阅 ----------

@router.get("/ical/token", response_model=ICalTokenResponse)
def get_ical_token(
    request: Request,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    """获取当前学生的 iCal 订阅链接"""
    token, path = ss.get_or_create_ical_token(db, student.id)
    db.commit()  # 确保 token 持久化（iCal 请求是另一个 session）
    url = full_url(request, path)
    token_row = ss.get_student_by_ical_token(db, token)
    last_accessed = token_row[1].last_accessed_at if token_row else None
    return {"token": token, "url": url, "last_accessed_at": last_accessed}


@router.post("/ical/token/reset", response_model=ICalTokenResponse)
def reset_ical_token(
    request: Request,
    student: Student = Depends(get_current_student),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """重置 iCal 订阅令牌（旧链接立即失效）"""
    token, path = ss.reset_ical_token(db, student.id)
    db.commit()
    url = full_url(request, path)
    log_operation(db, user, "重置 iCal 订阅令牌")
    return {"token": token, "url": url, "last_accessed_at": None}


def _etag_matches(header: str, etag: str) -> bool:
    """If-None-Match 是否命中当前 ETag（支持逗号列表、* 和 W/ 弱校验前缀）"""
    for item in header.split(","):
        item = item.strip()
        if item == "*":
            return True
        if item.startswith("W/"):
            item = item[2:]
        if item == etag:
            return True
    return False


# 注意：这个接口不走登录会话，纯 token 鉴权（放在 api_router 里但手动鉴权）
@router.get("/ical/{token}.ics")
def ical_feed(
    token: str,
    request: Request,
    download: bool = False,
    db: Session = Depends(get_db),
):
    """iCal 订阅端点（公开接口，通过 URL 中的 token 鉴权）

    返回标准 .ics 文件内容。默认内联返回，日历客户端按订阅 URL 拉取；在链接后
    加 `?download=1` 才按附件下载。支持 ETag / If-None-Match 返回 304。
    """
    result = ss.get_student_by_ical_token(db, token)
    if not result:
        # token 无效返回 404，不泄露「这个 token 曾经存在」
        raise HTTPException(status_code=404, detail="Not found")

    student_id, token_row = result
    student = db.query(Student).filter(Student.id == student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Not found")

    db.commit()  # 提交 last_accessed_at 的更新

    content = sics.generate_ical(db, student.id, student.name)
    etag = '"' + hashlib.sha256(content.encode("utf-8")).hexdigest()[:32] + '"'
    headers = {
        "ETag": etag,
        # 令牌在 URL 里，不让共享缓存保存；建议客户端 1 小时刷新一次
        "Cache-Control": "private, max-age=3600",
    }

    # 最近一次修改时刻作 Last-Modified（库里是本地时间，按 Asia/Shanghai 换算成 UTC）
    modified = (
        db.query(func.max(Schedule.updated_at))
        .filter(Schedule.student_id == student_id)
        .scalar()
    )
    if modified is not None:
        modified_utc = sics.as_utc(modified)
        headers["Last-Modified"] = http_date(modified_utc, usegmt=True)
        modified_utc = modified_utc.replace(microsecond=0)

    # 条件请求：ETag 优先，没有 ETag 再看 If-Modified-Since
    if_none_match = request.headers.get("if-none-match")
    if if_none_match:
        not_modified = _etag_matches(if_none_match, etag)
    else:
        since = request.headers.get("if-modified-since")
        try:
            not_modified = bool(
                since and modified is not None
                and modified_utc <= parsedate_to_datetime(since).astimezone(timezone.utc)
            )
        except (TypeError, ValueError):
            not_modified = False
    if not_modified:
        return Response(status_code=304, headers=headers)

    if download:
        headers["Content-Disposition"] = 'attachment; filename="schedule.ics"'
    return Response(
        content=content,
        media_type="text/calendar; charset=utf-8",
        headers=headers,
    )
