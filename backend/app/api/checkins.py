"""签到式点名：发布、公开信息、学生签到、提前结束

和「考勤记录」的分工：这里只负责收集谁签了到，**结算成到/请假/无应答**
由 services/checkin_service.py 统一做，产物是一条普通考勤记录。考勤页的
明细修改、备注、导出因此一行都不用改。

两条容易踩的规矩：
1. `/public/...` 这类固定路径必须定义在 `/{checkin_id}` 之前，否则
   `/api/checkins/public/xxx` 会先撞上 `{checkin_id}` 被当成数字解析（422）。
2. 站内信必须在建签到的事务 commit 之后发 —— notify 里的站内信写入自己会
   commit，提前发会把「建签到」这笔半截事务一起提交掉（全项目统一口径）。
"""

import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import resolve_session_secret, settings
from ..services.attendance_scope import scope_label_for_remaining, target_scope
from ..services import schedule_attendance_service as schedule_attendance
from ..database import get_db
from ..models import AttendanceItem, AttendanceRecord, Checkin, CheckinReceipt, CheckinTarget, Student, User
from ..schemas import (
    CheckinCreate,
    CheckinDetailResponse,
    CheckinListItem,
    CheckinListResponse,
    CheckinLocationResponse,
    CheckinPublicResponse,
    CheckinTitleUpdate,
    CheckinClaim,
    CheckinQrResponse,
    CheckinTargetResponse,
)
from ..services import display_name, log_operation, notify, recipients, settle_topic
from ..services.attendance_permission import ensure_manage_checkin
from ..services.checkin_result_notify_service import notify_all_arrived_if_ready
from ..services.checkin_service import (
    can_extend_checkin,
    CHECKIN_DIR,
    CHECKIN_ENDED,
    CHECKIN_ONGOING,
    CHECKIN_PAUSED,
    CHECKIN_PENDING,
    NETWORK_GRACE,
    approved_leave_nos,
    checkin_status,
    arrival_status,
    present_deadline,
    closing_time,
    Qualification,
    qualify,
    finalize_checkin,
    finalize_due,
    haversine_m,
    remove_checkin,
    remove_photos,
)
from ..services.share_service import share_path
from ..services.rolling_checkin_service import rolling_receipt, validate_frame, sign_frame, frame_number, create_receipt, cookie_name
from ..utils.links import full_url
from .deps import (
    admin_required,
    committee_required,
    get_client_ip,
    get_current_student,
    get_optional_user,
)

router = APIRouter(prefix="/api/checkins", tags=["签到"])


@router.get("/{checkin_id}/pdf", response_class=Response, responses={200: {"content": {"application/pdf": {}}}}, summary="预览或下载本场考勤签字记录 PDF（仅管理员）")
def attendance_sheet_pdf(
    checkin_id: int,
    download: bool = False,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    from ..services.attendance_pdf_service import sheet_response
    return sheet_response(db, "checkin_sheet", checkin_id, user, download, ip)

# 出勤状态的中文名（与 api/attendance.py 的 STATUS_LABELS 同一口径）
STATUS_LABELS = {"present": "到", "absent": "无应答", "leave": "请假", "late": "迟到"}

PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
MAX_PHOTO_BYTES = 10 * 1024 * 1024

# 原有的5分钟弱网保护：页面进入、登录和照片上传使用同一份有效资格。
# 它从个人取得资格起计时，与用户配置的宽限期、迟到期独立。
GRACE = NETWORK_GRACE


# ---------- 小工具 ----------

def _get_checkin(db: Session, checkin_id: int) -> Checkin:
    checkin = db.query(Checkin).filter(Checkin.id == checkin_id).first()
    if not checkin:
        raise HTTPException(status_code=404, detail="签到不存在")
    return checkin


def _get_by_code(db: Session, code: str) -> Checkin:
    checkin = db.query(Checkin).filter(Checkin.code == code).first()
    if not checkin:
        # 不知道 code 的人不该知道「有这么一场签到」（同投票的越权口径）
        raise HTTPException(
            status_code=404, detail="这次签到不存在或已被删除，链接已失效"
        )
    return checkin


def _new_code(db: Session) -> str:
    """12 位 URL 安全随机串。够长，猜不到；撞了换一个，最多试 5 次"""
    for _ in range(5):
        code = secrets.token_urlsafe(9)
        if not db.query(Checkin.id).filter(Checkin.code == code).first():
            return code
    raise HTTPException(status_code=500, detail="生成签到链接失败，请重试")


def _link(request: Request, checkin: Checkin) -> str:
    """对外分享的链接：真实路径，服务器能看到是哪一场

    不能用 `/#/checkin?code=…`：hash 后面的内容不会发给服务器，微信爬虫
    读不到这一场的 meta。真实路径由 nginx 返回 index.html 并注入 head 片段，
    浏览器落地后由 share-boot.js 映射到同一个应用内路由。
    """
    return full_url(request, share_path("checkin", checkin.code))


def _location_of(checkin: Checkin) -> CheckinLocationResponse | None:
    """只有坐标齐全才算「要求定位」；只写了个地点名不算"""
    if checkin.lat is None or checkin.lng is None:
        return None
    return CheckinLocationResponse(
        lat=checkin.lat,
        lng=checkin.lng,
        radius_m=checkin.radius_m or 0,
        name=checkin.location_name or "",
    )


def _signed_counts(db: Session, checkin_ids: list[int]) -> dict[int, int]:
    """一次分组查询把本页所有签到的已签人数拿回来，不要每条各查一遍"""
    if not checkin_ids:
        return {}
    rows = (
        db.query(CheckinTarget.checkin_id, func.count())
        .filter(
            CheckinTarget.checkin_id.in_(checkin_ids),
            CheckinTarget.signed_at.isnot(None),
        )
        .group_by(CheckinTarget.checkin_id)
        .all()
    )
    return {checkin_id: count for checkin_id, count in rows}


def _target_counts(db: Session, checkin_ids: list[int]) -> dict[int, int]:
    if not checkin_ids:
        return {}
    rows = (
        db.query(CheckinTarget.checkin_id, func.count())
        .filter(CheckinTarget.checkin_id.in_(checkin_ids))
        .group_by(CheckinTarget.checkin_id)
        .all()
    )
    return {checkin_id: count for checkin_id, count in rows}


def _list_item(
    request: Request,
    checkin: Checkin,
    target_count: int,
    signed_count: int,
) -> CheckinListItem:
    return CheckinListItem(
        id=checkin.id,
        code=checkin.code,
        mode=checkin.mode or "fixed",
        qr_interval=checkin.qr_interval or 30,
        title=checkin.title or "",
        status=checkin_status(checkin),
        created_by_name=checkin.created_by_name or "",
        created_at=checkin.created_at,
        start_at=checkin.start_at,
        end_at=checkin.end_at,
        grace_minutes=checkin.grace_minutes or 0,
        late_minutes=checkin.late_minutes or 0,
        present_until=min(present_deadline(checkin), closing_time(checkin)),
        close_at=closing_time(checkin),
        notify_on_start=bool(checkin.notify_on_start),
        start_notified_at=checkin.start_notified_at,
        target_count=target_count,
        signed_count=signed_count,
        link=_link(request, checkin),
    )


def _detail(db: Session, request: Request, checkin: Checkin) -> CheckinDetailResponse:
    targets = (
        db.query(CheckinTarget)
        .filter(CheckinTarget.checkin_id == checkin.id)
        .order_by(CheckinTarget.student_no)
        .all()
    )
    # 请假按「截止时刻」判：页面在截止前打开时，这标的是「不签会被算成请假」，
    # 而不是「现在就在请假」。结算用的是同一个参考时刻，两处不会打架
    reference = closing_time(checkin)
    leave_nos = approved_leave_nos(db, [t.student_no for t in targets], reference)
    # 结算后的出勤状态以考勤明细为准：班委在明细里改过之后，这里要跟着变
    status_by_no: dict[str, str] = {}
    if checkin.attendance_record_id:
        status_by_no = dict(
            db.query(AttendanceItem.student_no, AttendanceItem.status)
            .filter(AttendanceItem.record_id == checkin.attendance_record_id)
            .all()
        )
    base = _list_item(request, checkin, len(targets), sum(1 for t in targets if t.signed_at))
    return CheckinDetailResponse(
        **base.model_dump(),
        scope_label=checkin.scope_label_snapshot or f"{len(targets)}人",
        remark=checkin.remark or "",
        require_photo=bool(checkin.require_photo),
        camera_only=bool(checkin.camera_only),
        location=_location_of(checkin),
        created_by_no=checkin.created_by_no or "",
        closed_at=checkin.closed_at,
        finalized_at=checkin.finalized_at,
        can_extend=can_extend_checkin(checkin),
        attendance_record_id=checkin.attendance_record_id,
        targets=[
            CheckinTargetResponse(
                student_no=t.student_no,
                student_name=t.student_name or "",
                signed_at=t.signed_at,
                arrival_at=t.arrival_at,
                distance_m=t.distance_m,
                on_leave=t.student_no in leave_nos,
                status=status_by_no.get(t.student_no, (t.attendance_status or "present") if t.signed_at else ""),
                photo_url=(
                    f"/api/checkins/{checkin.id}/targets/{t.student_no}/photo"
                    if t.photo_file
                    else ""
                ),
            )
            for t in targets
        ],
    )


def _final_status(db, checkin, target):
    if not target:
        return ""
    if checkin.attendance_record_id:
        item = db.query(AttendanceItem).filter_by(record_id=checkin.attendance_record_id, student_no=target.student_no).first()
        if item:
            return item.status
    return (target.attendance_status or "present") if target.signed_at else ""


def _public_response(
    db: Session,
    request: Request,
    checkin: Checkin,
    *,
    is_login: bool,
    student_no: str | None,
    now: datetime | None = None,
) -> CheckinPublicResponse:
    target = None
    if student_no:
        target = (
            db.query(CheckinTarget)
            .filter(
                CheckinTarget.checkin_id == checkin.id,
                CheckinTarget.student_no == student_no,
            )
            .first()
        )
    reference = closing_time(checkin)
    on_leave = bool(
        target
        and approved_leave_nos(db, [target.student_no], reference)
    )
    now = now or datetime.now()
    status = checkin_status(checkin, now)
    qualification = _accepted_qualification(db, request, checkin, student_no or "", now)
    accepted_at = qualification.arrived_at if qualification else None
    open_until = qualification.until if status == CHECKIN_ENDED and qualification else None
    return CheckinPublicResponse(
        code=checkin.code,
        mode=checkin.mode or "fixed",
        qr_interval=checkin.qr_interval or 30,
        title=checkin.title or "",
        remark=checkin.remark or "",
        status=status,
        created_by_name=checkin.created_by_name or "",
        created_at=checkin.created_at,
        start_at=checkin.start_at,
        end_at=checkin.end_at,
        grace_minutes=checkin.grace_minutes or 0,
        late_minutes=checkin.late_minutes or 0,
        present_until=min(present_deadline(checkin), closing_time(checkin)),
        close_at=closing_time(checkin),
        require_photo=bool(checkin.require_photo),
        camera_only=bool(checkin.camera_only),
        location=_location_of(checkin),
        target_count=db.query(CheckinTarget)
        .filter(CheckinTarget.checkin_id == checkin.id)
        .count(),
        link=_link(request, checkin),
        is_login=is_login,
        is_target=target is not None,
        # 能不能签只由服务端给结论；前端拿这个字段决定按钮显不显示。
        # 已结束但还在开页宽限内的，同样算能签
        can_sign=bool(
            is_login
            and target is not None
            and target.signed_at is None
            and checkin.paused_at is None
            and (status != CHECKIN_PENDING and accepted_at is not None)
        ),
        signed_at=target.signed_at if target else None,
        arrival_at=target.arrival_at if target else None,
        my_status=_final_status(db, checkin, target),
        scan_required=bool(checkin.mode == "rolling" and not qualification and not (target and target.signed_at)),
        sign_status=qualification.status if qualification else "",
        my_distance_m=target.distance_m if target else None,
        on_leave=on_leave,
        grace_until=open_until,
    )


def _zip_part(text: str, limit: int = 30) -> str:
    """压缩包里文件名的一段：去掉斜杠、控制字符和空白

    签到标题是发布人随手写的（「周六晚点名」），姓名来自学生表；
    原样拼进 zip 路径会出现嵌套目录或解压失败
    """
    cleaned = "".join(
        "_" if char in '/\\:*?"<>|\r\n\t' or char.isspace() else char for char in (text or "")
    ).strip("._")
    return cleaned[:limit] or "未命名"


def _save_photo(file: UploadFile) -> str:
    """把签到照片写进 CHECKIN_DIR，返回 UUID 文件名

    只认后缀和大小、不解析图片 —— 与学生照片、请假证明的口径一致
    （student_photo_service.save_photo）。
    """
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in PHOTO_SUFFIXES:
        raise HTTPException(status_code=400, detail="只支持 JPG / PNG / WEBP 图片")
    data = file.file.read(MAX_PHOTO_BYTES + 1)
    if not data:
        raise HTTPException(status_code=400, detail="照片是空文件")
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=400, detail="照片不能超过 10MB")
    name = f"{uuid.uuid4().hex}{suffix}"
    (CHECKIN_DIR / name).write_bytes(data)
    return name


def _photo_token(checkin: Checkin, student_no: str, started_at: datetime, name: str) -> str:
    """把「谁、哪场签到、有效资格时间、传成了哪个文件」签成一个令牌

    时间保存的是上传前最早有效的进入/上传资格；跨过到场或迟到边界仍按该资格判断。
    不签名的话，改一下时间就能把截止后才开始传的照片算成截止前。
    """
    payload = f"{checkin.id}:{student_no}:{started_at.timestamp():.6f}:{name}"
    sig = hmac.new(
        resolve_session_secret().encode(), payload.encode(), hashlib.sha256
    ).hexdigest()[:32]
    return base64.urlsafe_b64encode(f"{payload}:{sig}".encode()).decode()


def _read_photo_token(token: str, checkin: Checkin, student_no: str, now: datetime | None = None) -> tuple[Qualification | None, str]:
    """验照片令牌，返回（有效进入/上传资格时间, 文件名）；不合法一律 400"""
    invalid = HTTPException(status_code=400, detail="照片凭证无效，请重新选择照片上传")
    try:
        raw = base64.urlsafe_b64decode(token.encode()).decode()
        payload, sig = raw.rsplit(":", 1)
        cid, no, ts, name = payload.split(":", 3)
    except (ValueError, UnicodeDecodeError):
        raise invalid

    expected = hmac.new(
        resolve_session_secret().encode(), payload.encode(), hashlib.sha256
    ).hexdigest()[:32]
    if (
        not hmac.compare_digest(sig, expected)
        or cid != str(checkin.id)
        or no != student_no
        or Path(name).name != name
    ):
        raise invalid
    return qualify(checkin, datetime.fromtimestamp(float(ts)), now or datetime.now()), name


def _open_cookie_name(checkin_id: int) -> str:
    """带上 id：同一浏览器同时开着两场签到，两份凭证互不覆盖"""
    return f"checkin_open_{checkin_id}"


def _open_token(checkin: Checkin, student_no: str | None, opened_at: datetime) -> str:
    """把「谁、哪场签到、几点打开的页面」签成 Cookie 凭证

    只证明服务器确认的进入时间；签到接口按所处阶段及原有弱网保护判定。游客打开时还不知道是谁，学号留空，登录后哪个本班账号都能接上。
    """
    payload = f"{checkin.id}:{student_no or ''}:{opened_at.timestamp():.6f}"
    sig = hmac.new(
        resolve_session_secret().encode(), payload.encode(), hashlib.sha256
    ).hexdigest()[:32]
    return base64.urlsafe_b64encode(f"{payload}:{sig}".encode()).decode()


def _read_open_token(
    token: str, checkin: Checkin, student_no: str
) -> datetime | None:
    """验开页凭证，返回打开时间；不合法一律当作没有

    这不是错误：没有凭证的普通签到照常按截止时间走，不该因为浏览器禁了 Cookie
    就回一句看不明白的 400。
    """
    try:
        raw = base64.urlsafe_b64decode(token.encode()).decode()
        payload, sig = raw.rsplit(":", 1)
        cid, no, ts = payload.split(":", 2)
        opened_at = datetime.fromtimestamp(float(ts))
    except (ValueError, UnicodeDecodeError, OverflowError, OSError):
        return None

    expected = hmac.new(
        resolve_session_secret().encode(), payload.encode(), hashlib.sha256
    ).hexdigest()[:32]
    if not hmac.compare_digest(sig, expected) or cid != str(checkin.id):
        return None
    # 游客凭证（no 为空）谁登录都能用；已登录时打开的凭证只认本人
    if no and no != student_no:
        return None
    return opened_at


def _accepted_qualification(
    db: Session | None,
    request: Request,
    checkin: Checkin,
    student_no: str,
    now: datetime | None = None,
    photo_qualification: Qualification | None = None,
) -> Qualification | None:
    now = now or datetime.now()
    if checkin.paused_at is not None or (checkin.start_at is not None and now < checkin.start_at):
        return None
    if getattr(checkin, "mode", "fixed") == "rolling":
        opened = rolling_receipt(db, request, checkin, student_no)
    else:
        token = request.cookies.get(_open_cookie_name(checkin.id), "")
        opened = _read_open_token(token, checkin, student_no) if token else None
    previous = sorted(moment for moment in (opened, photo_qualification.arrived_at if photo_qualification else None) if moment is not None)
    for moment in previous:
        result = qualify(checkin, moment, now)
        if result:
            return result
    if getattr(checkin, "mode", "fixed") != "rolling" and checkin.closed_at is None:
        status = arrival_status(checkin, now)
        if status:
            return Qualification(now, status, now + NETWORK_GRACE)
    return None


@router.post("/public/{code}/claim", response_model=CheckinPublicResponse, summary="验证滚动码并领取签到资格")
def claim_checkin(
    code: str,
    data: CheckinClaim,
    request: Request,
    response: Response,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    now = datetime.now()
    checkin = _get_by_code(db, code)
    validate_frame(checkin, data.token, now)
    student_no = getattr(user, "student_no", "") if user else ""
    if student_no and not db.query(CheckinTarget.id).filter_by(checkin_id=checkin.id, student_no=student_no).first():
        raise HTTPException(403, "你不在本次签到范围内")
    existing = rolling_receipt(db, request, checkin, student_no)
    # 有效扫码不会被轮询或刷新续期；重新扫到新码可以取得新的资格。
    if existing is None or now > existing + NETWORK_GRACE:
        key = create_receipt(db, checkin, student_no, now)
        response.set_cookie(
            cookie_name(checkin), key,
            max_age=max(60, int((closing_time(checkin) + NETWORK_GRACE - now).total_seconds())),
            path="/api/checkins", httponly=True, samesite="lax",
            secure=settings.session_cookie_secure or request.url.scheme == "https",
        )
        # 本次响应也使用新凭证，不等浏览器下一次请求。
        request._cookies = {**request.cookies, cookie_name(checkin): key}
    return _public_response(db, request, checkin, is_login=user is not None, student_no=student_no or None, now=now)


@router.get("/{checkin_id}/qr", response_model=CheckinQrResponse, summary="获取管理端投屏滚动码（当前码和上一轮有效）")
def checkin_qr(
    checkin_id: int,
    request: Request,
    response: Response,
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    now = datetime.now()
    finalize_due(db, now)
    checkin = _get_checkin(db, checkin_id)
    ensure_manage_checkin(checkin, user, "展示滚动码")
    if checkin.mode != "rolling":
        raise HTTPException(400, "此签到不是滚动码签到")
    response.headers["Cache-Control"] = "no-store"
    status = checkin_status(checkin, now)
    link = ""
    refresh_at = expires_at = None
    if status == CHECKIN_ONGOING:
        from urllib.parse import urlencode
        anchor = checkin.start_at or checkin.created_at
        refresh = anchor + timedelta(seconds=(frame_number(checkin, now) + 1) * checkin.qr_interval)
        refresh_at = refresh.timestamp()
        expires_at = min(refresh+timedelta(seconds=checkin.qr_interval), closing_time(checkin)).timestamp()
        link = _link(request, checkin) + "?" + urlencode({"qr": sign_frame(checkin, now)})
    return CheckinQrResponse(
        status=status, link=link, server_time=now.timestamp(),
        refresh_at=refresh_at, expires_at=expires_at,
        signed_count=_signed_counts(db, [checkin.id]).get(checkin.id, 0),
        target_count=_target_counts(db, [checkin.id]).get(checkin.id, 0),
        title=checkin.title, interval=checkin.qr_interval,
        remark=checkin.remark or "", end_at=checkin.end_at,
        present_until=min(present_deadline(checkin), closing_time(checkin)),
        close_at=closing_time(checkin), require_photo=bool(checkin.require_photo),
        camera_only=bool(checkin.camera_only), location=_location_of(checkin),
    )


# ---------- 班委端 ----------

@router.post("", response_model=CheckinDetailResponse, summary="发布签到（班委及以上）")
def create_checkin(
    data: CheckinCreate,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    schedule_event = schedule_attendance.resolve(db, user, data.schedule)
    title = data.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="标题不能为空")
    # 与投票同口径：前端传的是不带时区的串。带 Z / +08:00 的输入拿去和
    # naive 的 now() 比会抛 TypeError，静默去时区又会悄悄错 8 小时，所以直接拒
    if data.end_at.tzinfo is not None or (
        data.start_at is not None and data.start_at.tzinfo is not None
    ):
        raise HTTPException(
            status_code=400, detail="时间请用不带时区的写法，例如 2026-10-18 19:30"
        )
    if data.end_at <= datetime.now():
        raise HTTPException(status_code=400, detail="截止时间必须晚于当前时间")
    if data.start_at is not None and data.start_at >= data.end_at:
        raise HTTPException(status_code=400, detail="开始时间必须早于截止时间")

    # 去重、去空：同一学号传两次只会插一行（唯一约束兜底，但提前收拾干净）
    nos: list[str] = []
    seen: set[str] = set()
    for raw in data.targets:
        no = raw.strip()
        if no and no not in seen:
            seen.add(no)
            nos.append(no)
    if not nos:
        raise HTTPException(status_code=400, detail="至少要选一名同学")

    students = db.query(Student).filter(Student.student_no.in_(nos)).all()
    by_no = {s.student_no: s for s in students}
    missing = [no for no in nos if no not in by_no]
    if missing:
        raise HTTPException(
            status_code=400, detail=f"有 {len(missing)} 名同学不在名单中"
        )

    location = data.location
    checkin = Checkin(
        code=_new_code(db),
        title=title,
        mode=data.mode,
        qr_interval=data.qr_interval,
        remark=data.remark.strip(),
        created_by_no=user.student_no,
        created_by_name=display_name(db, user),
        created_at=datetime.now(),
        start_at=data.start_at,
        end_at=data.end_at,
        grace_minutes=data.grace_minutes,
        late_minutes=data.late_minutes,
        notify_on_start=bool(data.notify_on_start),
        require_photo=data.require_photo,
        # 不要求照片时这个开关没有意义，一律存 False，免得数据里留着矛盾的组合
        camera_only=bool(data.require_photo and data.camera_only),
        lat=location.lat if location else None,
        lng=location.lng if location else None,
        radius_m=location.radius_m if location else None,
        location_name=location.name.strip() if location else "",
    )
    checkin.scope_label_snapshot = target_scope(db, nos)
    db.add(checkin)
    db.flush()   # 拿到自增 id，targets 要用
    schedule_attendance.attach(db, schedule_event, checkin_id=checkin.id)

    # 姓名从 Student 表取，不信任前端传的名字
    db.add_all(
        [
            CheckinTarget(
                checkin_id=checkin.id,
                student_no=no,
                student_name=by_no[no].name,
            )
            for no in nos
        ]
    )
    log_operation(
        db,
        user,
        action="发布签到",
        target=title,
        detail=f"范围 {len(nos)} 人"
        + (f"，{data.start_at:%m-%d %H:%M} 开始" if data.start_at else "")
        + f"，截止 {data.end_at:%m-%d %H:%M}"
        + (
            "，需照片" + ("（现场拍摄）" if data.camera_only else "")
            if data.require_photo
            else ""
        )
        + ("，需定位" if location else "")
        + ("，开始时提醒" if data.notify_on_start else "，不提醒"),
        ip=get_client_ip(request),
    )
    db.commit()

    # 提醒只在「开始时刻」发生：发布即可签（开始时间为空或已到）就现在发，
    # 未来开始的交给 start_notify_service 到点发；关掉提醒则两边都不发。
    # commit 之后才通知（见文件头第 2 条）。逐个人调 recipients：范围是任意子集，
    # recipients 没有「批量学号」参数；班级几十人，循环最简单。
    # 不排除发布人：发布人自己在范围内时同样要签到，也得收到这条信。
    now = datetime.now()
    if checkin.notify_on_start and (checkin.start_at is None or checkin.start_at <= now):
        body = (
            (f"{checkin.start_at:%m-%d %H:%M} 开始，" if checkin.start_at else "")
            + f"截止 {checkin.end_at:%m-%d %H:%M}，打开链接完成签到"
        )
        for no in nos:
            notify(
                db,
                background,
                recipients(db, only_no=no),
                f"新签到：{title}",
                body,
                level="timeSensitive",
                # 站内信直接落到分享落地页：和列表、外链是同一张整页
                page=share_path("checkin", checkin.code),
                # 打上这场签到的标记：谁签完了，这条提醒就自动算已读
                topic=f"checkin:{checkin.id}",
            )
        checkin.start_notified_at = now
        db.commit()

    db.refresh(checkin)
    return _detail(db, request, checkin)


@router.get("", response_model=CheckinListResponse, summary="签到列表（班委及以上）")
def list_checkins(
    request: Request,
    _: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    finalize_due(db)
    checkins = db.query(Checkin).order_by(Checkin.id.desc()).all()
    ids = [c.id for c in checkins]
    signed = _signed_counts(db, ids)
    totals = _target_counts(db, ids)
    return CheckinListResponse(
        total=len(checkins),
        items=[
            _list_item(request, c, totals.get(c.id, 0), signed.get(c.id, 0))
            for c in checkins
        ],
    )


# 固定路径必须排在 /{checkin_id} 前面，否则 /api/checkins/public/xxx 会先撞上
# {checkin_id} 被当成数字解析，直接 422
@router.get(
    "/public/{code}",
    response_model=CheckinPublicResponse,
    summary="签到公开信息（凭链接，无需登录）",
)
def public_checkin(
    code: str,
    request: Request,
    response: Response,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    now = datetime.now()
    finalize_due(db)
    checkin = _get_by_code(db, code)
    student_no = getattr(user, "student_no", None) if user else None
    payload = _public_response(
        db,
        request,
        checkin,
        is_login=user is not None,
        student_no=student_no,
        now=now,
    )

    token = request.cookies.get(_open_cookie_name(checkin.id), "")
    previous = _read_open_token(token, checkin, student_no or "") if token else None
    can_open = checkin_status(checkin, now=now) != CHECKIN_ENDED or (
        checkin.closed_at is None and arrival_status(checkin, now) is not None
    )
    if getattr(checkin, "mode", "fixed") != "rolling" and can_open and arrival_status(checkin, now) and previous is None:
        response.set_cookie(
            _open_cookie_name(checkin.id),
            _open_token(checkin, student_no, now),
            max_age=min(7 * 24 * 3600, max(60, int((closing_time(checkin) + GRACE - now).total_seconds()))),
            path="/api/checkins", httponly=True, samesite="lax",
        )
    return payload


@router.get(
    "/share/{code}",
    summary="旧签到分享链接（302 到新地址）",
    include_in_schema=False,
)
def share_checkin(
    code: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """兼容老聊天里的链接：校验通过就 302 到新的真实路径

    新链接由 _link 直接给出 `/share/checkin/{code}`，这个接口只为已经发出去的
    旧链接保留。302 不用 301：以后路径再调时不会被浏览器永久锁死。
    """
    _get_by_code(db, code)
    return RedirectResponse(
        full_url(request, share_path("checkin", code)),
        status_code=302,
        headers={"Cache-Control": "no-store"},
    )


@router.post(
    "/{checkin_id}/pause",
    response_model=CheckinDetailResponse,
    summary="暂停签到（班委及以上）",
)
def pause_checkin(
    checkin_id: int,
    request: Request,
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """暂停收签到。**暂停不是结束**：恢复后照样能签；到截止时间还没恢复则照常自动结束"""
    finalize_due(db)
    checkin = _get_checkin(db, checkin_id)
    ensure_manage_checkin(checkin, user, "暂停这次签到")
    state = checkin_status(checkin)
    # 已经暂停时幂等返回，别把「什么时候暂停的」一直往后推
    if state == CHECKIN_PAUSED:
        return _detail(db, request, checkin)
    if state != CHECKIN_ONGOING:
        raise HTTPException(status_code=400, detail="只有进行中的签到才能暂停")

    checkin.paused_at = datetime.now()
    log_operation(
        db, user, action="暂停签到",
        target=f"{checkin.end_at:%Y-%m-%d} {checkin.title}",
        ip=get_client_ip(request),
    )
    db.commit()
    db.refresh(checkin)
    return _detail(db, request, checkin)


@router.post(
    "/{checkin_id}/resume",
    response_model=CheckinDetailResponse,
    summary="恢复签到（班委及以上）",
)
def resume_checkin(
    checkin_id: int,
    request: Request,
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """恢复收签到。

    和投票一样**不判当前状态、无条件清空**：暂停中过了截止时间的签到，
    这时候状态已经是「已结束」了，按状态判会回一句「没有暂停」；清掉没副作用。
    """
    finalize_due(db)
    checkin = _get_checkin(db, checkin_id)
    ensure_manage_checkin(checkin, user, "恢复这次签到")
    was_paused = checkin.paused_at is not None
    if was_paused:
        checkin.qr_version = (checkin.qr_version or 1) + 1
    checkin.paused_at = None
    if was_paused:
        log_operation(
            db, user, action="恢复签到",
            target=f"{checkin.end_at:%Y-%m-%d} {checkin.title}",
            ip=get_client_ip(request),
        )
        db.commit()
        db.refresh(checkin)
    return _detail(db, request, checkin)


@router.post(
    "/{checkin_id}/close",
    response_model=CheckinDetailResponse,
    summary="提前结束签到（班委及以上）",
)
def close_checkin(
    checkin_id: int,
    request: Request,
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    finalize_due(db)
    checkin = _get_checkin(db, checkin_id)
    ensure_manage_checkin(checkin, user, "结束这次签到")
    if checkin.finalized_at is not None:
        raise HTTPException(status_code=400, detail="这次签到已经结束")

    checkin.closed_at = datetime.now()
    log_operation(
        db,
        user,
        action="结束签到",
        target=checkin.title or "",
        detail="提前结束并结算",
        ip=get_client_ip(request),
    )
    db.commit()
    finalize_checkin(db, checkin)   # 立即结算，不用等任何人刷新页面
    db.refresh(checkin)
    return _detail(db, request, checkin)


@router.post(
    "/{checkin_id}/extend",
    response_model=CheckinDetailResponse,
    summary="延长签到截止时间 5 分钟（班委及以上）",
)
def extend_checkin(
    checkin_id: int,
    request: Request,
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """正常截止前可反复延长，每次 5 分钟，不设上限；宽限期和迟到期内不允许。

    三个边界由 end_at 推导，正常时段延长后记到、迟到和关闭时间整体顺延 5 分钟。
    """
    checkin = _get_checkin(db, checkin_id)
    ensure_manage_checkin(checkin, user, "延长这次签到")
    if checkin.finalized_at is not None:
        raise HTTPException(status_code=400, detail="这次签到已经结束")
    if not can_extend_checkin(checkin):
        raise HTTPException(
            status_code=400, detail="正常截止时间已过，不能再延长"
        )

    before = checkin.end_at
    checkin.end_at = before + timedelta(minutes=5)
    log_operation(
        db,
        user,
        action="延长签到",
        target=checkin.title or "",
        detail=f"截止 {before:%m-%d %H:%M} → {checkin.end_at:%m-%d %H:%M}",
        ip=get_client_ip(request),
    )
    db.commit()
    db.refresh(checkin)
    return _detail(db, request, checkin)


@router.post(
    "/{checkin_id}/remind",
    summary="提醒还没签到的同学（班委及以上）",
)
def remind_checkin(
    checkin_id: int,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """只给还没签到的人发站内信，已签的、范围外的人都不打扰。

    和发布时一样，notify 自己会 commit，必须放在这次请求的事务 commit 之后。
    """
    checkin = _get_checkin(db, checkin_id)
    if checkin_status(checkin) == CHECKIN_ENDED:
        raise HTTPException(status_code=400, detail="这次签到已经结束")

    unsigned = (
        db.query(CheckinTarget)
        .filter(
            CheckinTarget.checkin_id == checkin.id,
            CheckinTarget.signed_at.is_(None),
        )
        .all()
    )
    log_operation(
        db,
        user,
        action="提醒签到",
        target=checkin.title or "",
        detail=f"提醒 {len(unsigned)} 名未签到的同学",
        ip=get_client_ip(request),
    )
    db.commit()

    body = f"截止 {checkin.end_at:%m-%d %H:%M}，你还没签到，打开链接完成签到"
    for target in unsigned:
        notify(
            db,
            background,
            recipients(db, only_no=target.student_no),
            f"提醒签到：{checkin.title}",
            body,
            level="timeSensitive",
            page=share_path("checkin", checkin.code),
            topic=f"checkin:{checkin.id}",
        )
    return {"ok": True, "reminded": len(unsigned)}


@router.get(
    "/{checkin_id}",
    response_model=CheckinDetailResponse,
    summary="签到详情（班委及以上）",
)
def get_checkin(
    checkin_id: int,
    request: Request,
    _: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    finalize_due(db)
    return _detail(db, request, _get_checkin(db, checkin_id))


@router.patch(
    "/{checkin_id}",
    response_model=CheckinDetailResponse,
    summary="改签到标题（班委及以上）",
)
def update_checkin_title(
    checkin_id: int,
    data: CheckinTitleUpdate,
    request: Request,
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """列表的「备注」列显示的、关键词搜索搜的，都是这里改的标题。

    标题不能清空：空标题在列表里认不出是哪次签到，也没法搜。
    """
    checkin = _get_checkin(db, checkin_id)
    title = data.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="标题不能为空")

    before = checkin.title or ""
    if title != before:
        checkin.title = title
        log_operation(
            db,
            user,
            action="修改签到标题",
            target=f"{checkin.end_at:%Y-%m-%d} {before}",
            detail=f"「{before}」→「{title}」",
            ip=get_client_ip(request),
        )
        db.commit()
        db.refresh(checkin)
    return _detail(db, request, checkin)


@router.delete("/{checkin_id}", summary="删除一次签到（班委及以上）")
def delete_checkin(
    checkin_id: int,
    request: Request,
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """删掉签到本身、签到照片，以及结算时生成的那条考勤记录。

    反过来，在考勤列表里删那条生成的考勤也会连这次签到一起删
    （见 attendance.delete_attendance），两边都不留指空的数据。
    """
    checkin = _get_checkin(db, checkin_id)
    ensure_manage_checkin(checkin, user, "删除这次签到")
    targets = (
        db.query(CheckinTarget)
        .filter(CheckinTarget.checkin_id == checkin_id)
        .all()
    )

    log_operation(
        db,
        user,
        action="删除签到",
        target=f"{checkin.end_at:%Y-%m-%d} {checkin.title}",
        detail=f"应到 {len(targets)} 人，已签 {sum(1 for t in targets if t.signed_at)} 人"
        + ("，结算生成的考勤记录一并删除" if checkin.attendance_record_id else ""),
        ip=get_client_ip(request),
        target_student_nos=[t.student_no for t in targets],
    )
    photo_files = remove_checkin(db, checkin)
    db.commit()
    # 签到没了，谁收件箱里那条「开始签到」也就作废了（topic 是字符串，记录删了照样对得上）
    settle_topic(db, f"checkin:{checkin_id}")
    # 事务成功后再删照片文件；回滚时照片还留着
    remove_photos(photo_files)
    return {"ok": True}


@router.delete(
    "/{checkin_id}/targets/{student_no}",
    response_model=CheckinDetailResponse,
    summary="把某人移出这次签到范围（班委及以上）",
)
def remove_checkin_target(
    checkin_id: int,
    student_no: str,
    request: Request,
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """事后把一个人从这次签到范围里移出，不可恢复。

    - 还没结束（含宽限期 / 迟到期）：删掉他的签到目标，他就不能再签；
      已经签过的连同签到记录、照片一起删掉，结算时不会再有这个人；
    - 已结算：同时删掉结算生成的那条考勤明细，签到详情与考勤记录的计数、
      「范围」标记一起改成剩余人数；如果签到由本场生成，考勤记录的范围也同步。
      范围标记一律降级成「N人」（「全班/团员/班委」等 → 剩余 N 人，
      本来就是「N人」→「N-1人」）。
    - 范围里最后一人不能删除。
    """
    finalize_due(db)
    checkin = _get_checkin(db, checkin_id)
    ensure_manage_checkin(checkin, user, "把学生移出签到范围")

    target = (
        db.query(CheckinTarget)
        .filter(
            CheckinTarget.checkin_id == checkin.id,
            CheckinTarget.student_no == student_no,
        )
        .first()
    )
    if not target:
        raise HTTPException(status_code=404, detail="该学生不在这条签到记录里")

    # 范围里只剩最后一个人时不能删：留下空签到没有意义，也会把范围标成「0人」
    total_targets = (
        db.query(func.count(CheckinTarget.id))
        .filter(CheckinTarget.checkin_id == checkin.id)
        .scalar()
        or 0
    )
    if total_targets <= 1:
        raise HTTPException(status_code=400, detail="范围里最后一位同学不能删除")

    name = target.student_name or ""
    was_signed = target.signed_at is not None
    sign_text = (
        f"已签到（{STATUS_LABELS.get(target.attendance_status or 'present', target.attendance_status or 'present')}）"
        if was_signed
        else "未签到"
    )
    photo_file = target.photo_file
    if photo_file:
        sign_text += "，签到照片一并删除"

    db.delete(target)
    final_status_text = ""
    if checkin.attendance_record_id:
        item = (
            db.query(AttendanceItem)
            .filter(
                AttendanceItem.record_id == checkin.attendance_record_id,
                AttendanceItem.student_no == student_no,
            )
            .first()
        )
        if item:
            final_status_text = f"，出勤状态「{STATUS_LABELS.get(item.status, item.status)}」一并删除"
            db.delete(item)
    # 这个人已领的签到资格一并清掉，免得留下指向已移出人员的凭证
    db.query(CheckinReceipt).filter(
        CheckinReceipt.checkin_id == checkin.id,
        CheckinReceipt.student_no == student_no,
    ).delete(synchronize_session=False)
    db.flush()

    remaining = (
        db.query(func.count(CheckinTarget.id))
        .filter(CheckinTarget.checkin_id == checkin.id)
        .scalar()
        or 0
    )
    label = scope_label_for_remaining(remaining)
    checkin.scope_label_snapshot = label
    if checkin.attendance_record_id:
        record = db.get(AttendanceRecord, checkin.attendance_record_id)
        if record:
            record.scope_label_snapshot = label
            record.scope = f"签到·{remaining}人"

    log_operation(
        db,
        user,
        action="移出签到范围",
        target=f"{checkin.end_at:%Y-%m-%d} {checkin.title}",
        detail=f"{name}({student_no})：{sign_text}{final_status_text}，移出范围（范围标记改为 {label}）",
        ip=get_client_ip(request),
        target_student_nos=[student_no],
    )
    db.commit()
    # 事务成功后再删照片文件，回滚时照片还在
    if photo_file:
        remove_photos([Path(photo_file).name])
    db.refresh(checkin)
    return _detail(db, request, checkin)


@router.get(
    "/{checkin_id}/photos/export",
    summary="打包下载签到照片（班委及以上）",
)
def export_checkin_photos(
    checkin_id: int,
    _: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """把这次签到的照片打成一个 zip：学号_姓名.jpg

    为什么要整包下：核对材料时一张张点开太慢，手机上更是十几秒一次。
    盘上文件没了的跳过（签到照片会被清理，库里的 photo_file 可能指着旧名字）；
    一个都没剩下就明说，别给一个空压缩包让人以为下载失败。
    """
    checkin = _get_checkin(db, checkin_id)
    targets = (
        db.query(CheckinTarget)
        .filter(CheckinTarget.checkin_id == checkin.id, CheckinTarget.photo_file.isnot(None))
        .order_by(CheckinTarget.student_no)
        .all()
    )
    entries: list[tuple[str, Path]] = []
    for target in targets:
        stored = Path(str(target.photo_file or "")).name
        path = CHECKIN_DIR / stored
        if stored and path.is_file():
            name = f"{target.student_no}_{_zip_part(target.student_name or '')}{path.suffix or '.jpg'}"
            entries.append((name, path))
    if not entries:
        raise HTTPException(status_code=404, detail="这次签到没有可下载的照片")

    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as bundle:
        for name, path in entries:
            bundle.write(path, name)
    day = f"{(checkin.closed_at or checkin.end_at or datetime.now()):%Y%m%d}"
    filename = f"签到_{_zip_part(checkin.title or '照片')}_{day}_照片.zip"
    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename*=utf-8''{quote(filename, safe='')}",
            "Cache-Control": "no-store",
        },
    )


@router.get(
    "/{checkin_id}/targets/{student_no}/photo",
    summary="查看签到照片（班委及以上）",
)
def get_checkin_photo(
    checkin_id: int,
    student_no: str,
    _: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    target = (
        db.query(CheckinTarget)
        .filter(
            CheckinTarget.checkin_id == checkin_id,
            CheckinTarget.student_no == student_no,
        )
        .first()
    )
    if not target or not target.photo_file:
        raise HTTPException(status_code=404, detail="没有签到照片")
    # 只取 basename：库里的值是我们自己生成的 UUID 文件名，仍然不拼路径
    path = CHECKIN_DIR / Path(target.photo_file).name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="照片文件已丢失")
    return FileResponse(path, headers={"Cache-Control": "no-store"})


# ---------- 公开端 ----------

@router.post(
    "/public/{code}/photo",
    summary="先上传签到照片（需登录且在范围内）",
)
async def upload_checkin_photo(
    code: str,
    request: Request,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    """选中照片就传上来，不等点「签到」。

    在读取请求体前记录上传开始时间；若有仍有效的更早进入凭证，沿用那次资格。
    正常截止和配置宽限期内取得资格记到，迟到期内取得资格记迟到；跨阶段上传
    不改变仍有效的先前资格。原有5分钟弱网保护从个人取得资格的时刻起计算；过期后仅可在迟到期内续用并记迟到。

    不使用 File(...) 参数，避免等请求体收完才记录时间；返回绑定本人和本场签到的
    签名令牌，提交签到时再检查资格是否仍有效。
    """
    started_at = datetime.now()
    finalize_due(db)
    checkin = _get_by_code(db, code)
    if checkin_status(checkin, now=started_at) == CHECKIN_PENDING:
        raise HTTPException(status_code=400, detail="签到还没开始")
    if checkin.paused_at is not None:
        raise HTTPException(status_code=400, detail="签到已暂停，等发布人恢复后才能签到")
    qualification = _accepted_qualification(db, request, checkin, student.student_no, started_at)
    if qualification is None:
        raise HTTPException(status_code=400, detail="签到已经结束")

    target = (
        db.query(CheckinTarget)
        .filter(
            CheckinTarget.checkin_id == checkin.id,
            CheckinTarget.student_no == student.student_no,
        )
        .first()
    )
    if not target:
        raise HTTPException(status_code=400, detail="你不在本次签到范围内")
    if target.signed_at is not None:
        raise HTTPException(status_code=400, detail="你已签到，不用重复提交")

    form = await request.form()
    photo = form.get("photo")
    # 用属性判断而不是 isinstance：request.form() 给的是 Starlette 的 UploadFile，
    # 和 fastapi.UploadFile 不是同一个类，isinstance 会恒为 False
    if not getattr(photo, "filename", ""):
        raise HTTPException(status_code=400, detail="请选择一张照片")

    name = _save_photo(photo)
    return {"token": _photo_token(checkin, student.student_no, qualification.arrived_at, name)}


@router.post(
    "/public/{code}/sign",
    response_model=CheckinPublicResponse,
    summary="学生签到（需登录且在范围内）",
)
def sign_checkin(
    code: str,
    request: Request,
    background: BackgroundTasks,
    lat: float | None = Form(None, description="GCJ-02 纬度"),
    lng: float | None = Form(None, description="GCJ-02 经度"),
    photo_token: str | None = Form(None, description="先上传照片拿到的令牌"),
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    now = datetime.now()
    finalize_due(db)
    checkin = _get_by_code(db, code)
    # 未开始不能签。必须先拦：这时参考时刻（截止）还在未来，开页凭证会被
    # 后面的宽限判据误当成「已结束但在窗口内」
    if checkin_status(checkin) == CHECKIN_PENDING:
        raise HTTPException(status_code=400, detail="签到还没开始")
    if checkin.paused_at is not None:
        raise HTTPException(status_code=400, detail="签到已暂停，等发布人恢复后才能签到")

    # 照片已经先传完了，这里只验令牌。上传统计的是「开始传」的时刻：
    # 截止前开始传、传完才点签到，仍然算数
    photo_file: str | None = None
    photo_qualification = None
    if photo_token:
        photo_qualification, photo_file = _read_photo_token(
            photo_token, checkin, student.student_no, now
        )
        if not (CHECKIN_DIR / photo_file).is_file():
            raise HTTPException(status_code=400, detail="照片已失效，请重新选择上传")

    qualification = _accepted_qualification(db, request, checkin, student.student_no, now, photo_qualification)
    if qualification is None:
        raise HTTPException(status_code=400, detail="签到已经结束")
    accepted_at = qualification.arrived_at
    signed_status = qualification.status

    target = (
        db.query(CheckinTarget)
        .filter(
            CheckinTarget.checkin_id == checkin.id,
            CheckinTarget.student_no == student.student_no,
        )
        .first()
    )
    if not target:
        raise HTTPException(status_code=400, detail="你不在本次签到范围内")
    if target.signed_at is not None:
        raise HTTPException(status_code=400, detail="你已签到，不用重复提交")

    distance: int | None = None
    if checkin.lat is not None and checkin.lng is not None:
        if lat is None or lng is None:
            raise HTTPException(status_code=400, detail="本次签到需要获取你的位置")
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise HTTPException(status_code=400, detail="位置坐标不合法")
        distance = round(haversine_m(checkin.lat, checkin.lng, lat, lng))
        if distance > (checkin.radius_m or 0):
            raise HTTPException(
                status_code=400,
                detail=f"你距离签到地点约 {distance} 米，超出允许范围"
                f"（{checkin.radius_m or 0} 米）",
            )

    if checkin.require_photo and not photo_file:
        raise HTTPException(status_code=400, detail="本次签到需要上传一张照片")

    # 条件 UPDATE 抢签到权：两个请求同时提交时，只有第一个 signed_at 还是空的人能改到。
    # 失败时**不要**删照片：同一个照片令牌可能被重复提交，第一个请求已经把它
    # 挂到签到记录上，第二个删掉就成了坏图；宁可留一个没被引用的文件。
    claimed = (
        db.query(CheckinTarget)
        .filter(
            CheckinTarget.id == target.id,
            CheckinTarget.signed_at.is_(None),
        )
        .update(
            {
                CheckinTarget.signed_at: now,
                CheckinTarget.arrival_at: accepted_at,
                CheckinTarget.attendance_status: signed_status,
                CheckinTarget.lat: lat,
                CheckinTarget.lng: lng,
                CheckinTarget.distance_m: distance,
                CheckinTarget.photo_file: photo_file,
                CheckinTarget.ip: get_client_ip(request),
            },
            synchronize_session=False,
        )
    )
    if not claimed:
        raise HTTPException(status_code=400, detail="你已签到，不用重复提交")

    db.commit()
    db.refresh(checkin)

    # 已经签到了：这条签到的「开始 / 提醒签到」对他就不再是待办，
    # 自动算已读（只清他自己的 —— 别人还没签，红点得留着）
    settle_topic(db, f"checkin:{checkin.id}", student_no=student.student_no)

    # 过了点才签上：结算可能已经跑过，把考勤明细里这个人从「无应答/请假」
    # 改回「到」，否则签到记录和考勤明细会对不上
    if checkin.finalized_at is not None and checkin.attendance_record_id:
        # 条件更新防止补交与人工更正并发时覆盖管理员刚保存的结果。
        db.query(AttendanceItem).filter(
            AttendanceItem.record_id == checkin.attendance_record_id,
            AttendanceItem.student_no == student.student_no,
            AttendanceItem.manually_edited.is_(False),
        ).update({AttendanceItem.status: signed_status}, synchronize_session=False)
        db.commit()

    # 应到的人都签到了就没必要再等截止：立即结束并结算。
    # 已经结算过的（上面那种过了点才签上的）不用再走一遍。
    # 最后一个签的人拿到的就是「已结束」，页面上直接能看到最终结果
    if checkin.finalized_at is None:
        unsigned = (
            db.query(CheckinTarget)
            .filter(
                CheckinTarget.checkin_id == checkin.id,
                CheckinTarget.signed_at.is_(None),
            )
            .count()
        )
        if unsigned == 0:
            checkin.closed_at = datetime.now()
            db.commit()
            finalize_checkin(db, checkin)

    # 应到人员（不含有效请假）到齐时另发结果通知；只通知发起人，不影响上面的结算。
    notify_all_arrived_if_ready(db, checkin, background)

    return _public_response(
        db,
        request,
        checkin,
        is_login=True,
        student_no=student.student_no,
    )
