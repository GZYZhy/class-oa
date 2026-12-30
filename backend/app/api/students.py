import json
import os
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..config import BASE_DIR

from ..utils.attachments import MAX_ATTACHMENT_BYTES
from ..database import get_db
from ..models import (
    ArchiveViewRequest,
    CertificateRequest,
    SubmissionRequest,
    ChangeRequest,
    EvPassRequest,
    LeaveRequest,
    PushSubscription,
    SignPhotoRequest,
    Student,
    User,
)
from ..schemas import (
    StudentResponse,
    StudentListResponse,
    StudentCreate,
    StudentCreateResponse,
    StudentUpdate,
    DrawLogRequest,
    BatchDeleteRequest,
    student_response,
    student_list_item,
    FileHashResponse,
)
from ..services import (
    TOKEN_SOURCE_STUDENT_REMARK,
    get_student,
    get_student_by_no,
    get_students,
    get_statistics,
    get_filter_options,
    create_account_for,
    create_student,
    update_student,
    delete_student,
    log_operation,
    log_user_file_access,
    make_watermark_token,
)
from ..services.student_service import SENSITIVE_SORT_FIELDS
from ..services.archive_access_service import (
    has_full_archive_access,
    is_own_record,
)
# 三个办件的「没办结」口径（含受理、待补正两档），与红点、列表 open 档同源
from ..services.review_flow import STATUS_PENDING, UNFINISHED
from ..utils.media_type import guess_media_type
from ..utils.pdf_download import watermarked_download_response
from ..utils.file_digest import ensure_stable_download, file_hash_payload
from ..utils.student_fields import describe_changes
from ..services.student_import_service import (
    parse_excel,
    save_preview,
    load_preview,
    import_students,
    cleanup_expired_previews,
)
from .work_archive import reconcile_archive_accounts
# 照片领域的规则（后缀白名单 / 大小上限 / 类型→列名 / 落盘与取回）只在
# student_photo_service 里定义一份，单张上传、批量导入、修改申请三处共用
from ..services.student_photo_service import (
    IMPORT_PHOTO_FIELDS,
    PHOTO_FIELDS,
    PHOTO_TYPE_LABELS,
    save_photo,
    remove_photo,
    photo_path,
    photo_response,
    save_zip,
    load_zip,
    drop_zip,
    preview as preview_photo_zip,
    apply as apply_photo_zip,
)
from ..schemas import (
    ImportPreviewResponse,
    ImportConfirmRequest,
    ImportResultResponse,
    PhotoZipPreviewResponse,
    PhotoZipConfirmRequest,
    PhotoZipResultResponse,
)
from .certificates import student_files as certificate_files
from .submissions import student_files as submission_files
from .deps import (
    get_current_user,
    get_current_student,
    committee_required,
    admin_required,
    is_committee,
    is_admin,
    get_client_ip,
)
from .ev_passes import student_files as ev_pass_files

router = APIRouter(prefix="/api/students", tags=["学生信息"])

# 班委能改的字段：备注和它的附件。姓名、学号、身份证号这些只能由管理员改
COMMITTEE_EDITABLE_FIELDS = {"remark", "remark_attachments"}

# ---------- 备注附件 ----------
# 附件存放目录
REMARK_ATTACH_DIR = Path(
    os.environ.get("REMARK_ATTACH_DIR") or (BASE_DIR / "data" / "remark_attachments")
)
REMARK_ATTACH_DIR.mkdir(parents=True, exist_ok=True)

# 允许的附件类型：在通知附件白名单基础上加上压缩包（zip/rar/7z）
ALLOWED_REMARK_ATTACH_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".heic", ".heif",
    ".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm",
    ".mp3", ".m4a", ".wav",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".pdf", ".txt", ".md", ".wps", ".et", ".dps",
    ".zip", ".rar", ".7z",
}

MAX_REMARK_ATTACH_SIZE = MAX_ATTACHMENT_BYTES   # 单文件 50MB
MAX_REMARK_NEW_ATTACHMENTS = 3               # 单次编辑最多新增几个
MAX_REMARK_ATTACHMENTS_TOTAL = 15            # 每个学生备注总附件数上限


def _safe_remark_attach_name(original: str) -> str:
    """校验后缀并生成安全存盘名（UUID + 后缀）；不合法抛 400"""
    ext = Path(original).suffix.lower() if original else ""
    if ext not in ALLOWED_REMARK_ATTACH_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的附件类型：{ext or '（无后缀）'}，仅支持图片 / 视频 / 音频 / 文档 / 压缩包",
        )
    return f"{uuid.uuid4().hex}{ext}"


def _parse_remark_attachments(student: Student) -> list:
    """从库里的 JSON 串读附件列表；读不出来就当没有"""
    if not student.remark_attachments:
        return []
    try:
        items = json.loads(student.remark_attachments or "")
    except (ValueError, TypeError):
        return []
    return items if isinstance(items, list) else []


def _photo_field(photo_type: str) -> str:
    """把前端传的 type 映射成列名，非法值直接拒绝"""
    field = PHOTO_FIELDS.get(photo_type)
    if not field:
        # 类型清单从 PHOTO_FIELDS 现取，别写死：原先那句「只能是 gaokao 或 on_site」
        # 在加了自备证件照之后就成了误报
        raise HTTPException(
            status_code=400, detail="照片类型只能是 " + " / ".join(PHOTO_FIELDS)
        )
    return field


def _check_import_type(photo_type: str) -> None:
    """打包导入（zip）认的类型校验 —— 比通用照片接口多一个「签字」

    两个清单分开，不是笔误：**单张取图只认 PHOTO_FIELDS，签字不在里面**。
    照片那条链路的权限是「能看这个学生就能看他的照片」，而签字要凭管理员审批
    （见 api/sign_photos.py），混进去等于开一条绕过审批的直通车。
    打包导入是管理员的动作，跟照片没区别，所以认签字。
    """
    if photo_type not in IMPORT_PHOTO_FIELDS:
        raise HTTPException(
            status_code=400, detail="照片类型只能是 " + " / ".join(IMPORT_PHOTO_FIELDS)
        )


def _save_photo_or_400(file: UploadFile) -> str:
    """落盘一张照片；后缀 / 大小 / 空文件不合规时把 service 的话原样转成 400"""
    try:
        return save_photo(file)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


def _remove_files(paths: list[Path]) -> None:
    """按路径删文件，文件已经不在了也不报错（理由同 remove_photo）

    用在删学生的时候：证明/通行证的附件和成品文件跟着记录一起清掉。
    """
    from ..services.scan_original_service import remove_with_original

    for path in paths:
        try:
            remove_with_original(path.parent, path.name)
        except OSError:
            pass


def _pending_blockers(db: Session, student: Student) -> list[str]:
    """这个学生现在还不能删的理由（空列表 = 可以删）

    单条删除和批量删除共用这一份判断。两处各写一遍的话，以后加一类申请就得改两个
    地方，漏掉一个就会出现「批量能删、单条删不了」这种自相矛盾的行为。

    拦住的是**没办结**的申请：办件还挂在半路上，学生先没了的话，班委点「通过」
    会撞上「学生不存在」，那些待办就没法收尾了。

    ⚠️ 判据是「算不算办件」，**不是**「挂在学号上还是主键上」—— 后者只是查询方式，
    跟要不要受理没关系（信息修改走学号却不受理，证明走主键却要受理）。三个办件认
    UNFINISHED，待补正那种也得留住学生（不然班委收不了尾）；另外两类没有受理环节，
    只认 pending。所以每一行自带自己的状态条件，不按挂靠方式分组。
    """
    blockers = []
    # (模型, 这条记录属不属于这个学生, 文案, 算「没办结」的状态)
    checks = (
        # 请假、信息修改按**学号**挂（它们存了姓名学号快照，本来就不依赖学生表）
        (LeaveRequest, LeaveRequest.student_no == student.student_no,
         "待处理的请假申请", UNFINISHED),
        (ChangeRequest, ChangeRequest.student_no == student.student_no,
         "待审核的信息修改申请", (STATUS_PENDING,)),
        # 证明、通行证、签字查看申请按**学生主键**挂
        (CertificateRequest, CertificateRequest.student_id == student.id,
         "待处理的证明开具", UNFINISHED),
        (SubmissionRequest, SubmissionRequest.student_id == student.id,
         "待处理的报送盖章", UNFINISHED),
        (EvPassRequest, EvPassRequest.student_id == student.id,
         "待处理的电动车通行证", UNFINISHED),
        (SignPhotoRequest, SignPhotoRequest.student_id == student.id,
         "待审核的签字查看申请", (STATUS_PENDING,)),
        (ArchiveViewRequest, ArchiveViewRequest.student_id == student.id,
         "待审核的档案查看申请", (STATUS_PENDING,)),
    )
    for model, belongs, label, statuses in checks:
        n = db.query(model).filter(belongs, model.status.in_(statuses)).count()
        if n:
            blockers.append(f"{n} 条{label}")
    return blockers


def _ensure_can_view(user: User, student: Student) -> None:
    """班委及以上能看任何人的信息，普通学生只能看自己"""
    if not is_committee(user) and student.student_no != user.student_no:
        raise HTTPException(status_code=403, detail="只能查看自己的信息")


@router.get("", response_model=StudentListResponse, summary="学生列表（支持筛选、搜索、排序）")
def list_students(
    user: User = Depends(committee_required),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=500),
    keyword: str | None = None,
    gender: str | None = None,
    ethnicity: str | None = None,
    political_status: str | None = None,
    hometown: str | None = None,
    dormitory: str | None = None,
    class_position: str | None = None,
    league_position: str | None = None,
    is_poor: str | None = None,
    is_commuting: str | None = None,
    school_status: str | None = None,
    birthday_days: int | None = Query(None, ge=1, le=365),
    sort_by: str | None = None,
    sort_order: str = Query("asc"),
    db: Session = Depends(get_db),
):
    """学生列表。班委只能看到允许的字段，也不能用敏感条件反查

    「近期生日」「贫困生」筛选和按出生日期 / 高考分数 / 报到时间排序，都会把被隐藏
    的字段重新暴露出来（哪怕只暴露顺序或是否命中），所以只给管理员用。关键词搜索
    同理：见 services/student_service.py 里的 PUBLIC_KEYWORD_SEARCH_COLUMNS。
    """
    include_sensitive = is_admin(user)
    if not include_sensitive:
        if birthday_days is not None:
            raise HTTPException(status_code=403, detail="近期生日筛选仅管理员可用")
        if is_poor:
            raise HTTPException(status_code=403, detail="贫困生筛选仅管理员可用")
        if sort_by in SENSITIVE_SORT_FIELDS:
            raise HTTPException(status_code=403, detail="该排序仅管理员可用")

    items, total = get_students(
        db,
        skip=(page - 1) * page_size,
        limit=page_size,
        keyword=keyword,
        gender=gender,
        ethnicity=ethnicity,
        political_status=political_status,
        hometown=hometown,
        dormitory=dormitory,
        class_position=class_position,
        league_position=league_position,
        is_poor=is_poor,
        is_commuting=is_commuting,
        school_status=school_status,
        birthday_days=birthday_days,
        sort_by=sort_by,
        sort_order=sort_order,
        include_sensitive=include_sensitive,
    )
    role = user.role or "student"
    return {
        "total": total,
        "items": [
            student_list_item(student, role, is_self=is_own_record(user, student))
            for student in items
        ],
    }


@router.get("/statistics", summary="统计数据")
def statistics(user: User = Depends(committee_required), db: Session = Depends(get_db)):
    """班委只拿公开范围内的分布；敏感分布（贫困、分数、年龄、考生信息）只给管理员"""
    return get_statistics(db, include_sensitive=is_admin(user))


@router.get("/filter-options", summary="筛选下拉选项")
def filter_options(_: User = Depends(committee_required), db: Session = Depends(get_db)):
    return get_filter_options(db)


# 和 /statistics、/me 一样属于固定路径，必须定义在 /{student_id} 之前
@router.post("/draw", summary="上报抽签（写操作日志）")
def log_draw(
    data: DrawLogRequest,
    request: Request,
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """抽签结束后记一条日志

    权限沿用列表接口的 committee_required。「点一回取一个」在一次会话里可能点
    几十下，但那属于同一次抽签 —— 由前端在关闭弹窗时上报一次，这里只收一条。

    **日志里不写抽中了谁**，详情只有人数：抽签结果是当场用掉的，把名字留下来
    反而成了「谁被抽中过」的名册。
    """
    log_operation(
        db,
        user,
        action="抽签",
        target=data.scope,
        detail=f"抽取了 {data.count} 人",
        ip=get_client_ip(request),
    )
    db.commit()
    return {"message": "已记录"}


@router.get("/me/photo", summary="当前用户头像（自己的高考照片）")
def my_photo(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    u: str = "",
):
    """u 参数仅用于前端绕过浏览器缓存（切换账号时 URL 不同），后端不使用"""
    student = (
        db.query(Student).filter(Student.student_no == current_user.student_no).first()
    )
    if not student:
        # 域外账号没有学生记录，头像走 /api/auth/avatar，这里直接说没有
        raise HTTPException(status_code=404, detail="照片不存在")
    return _serve_photo(student, "gaokao")


# 注意：/me 必须定义在 /{student_id} 之前，否则会被后者当成学号解析而报 422
@router.get("/me", response_model=StudentResponse, summary="我的信息（当前登录者自己那条）")
def read_my_info(
    user: User = Depends(get_current_user),
    student: Student = Depends(get_current_student),
):
    # 一定要带 is_self：班委角色如果按「看别人」裁剪，连自己的身份证号、
    # 实地采集照片都会被隐藏。这里查的就是本人，不是班委在查别的同学。
    data = student_response(student, user.role or "student", is_self=True)
    # 备注一律不给：它是班委内部记录，本人不该读到别人对自己的评价。
    # 班委要看（包括自己的），走 /students/{id}，那里按角色放行，和「学生信息」同一口径。
    # 前端档案页也不显示这一格，这里再挡一道 —— 别让它在接口里露出来
    data.remark = None
    data.remark_attachments = []
    return data


@router.get("/{student_id}/photo", summary="指定学生照片")
def student_photo(
    student_id: int,
    type: str = Query("gaokao", description="gaokao=高考照片, on_site=实地采集, id=自备证件照"),
    # 版本号：只用于让浏览器别拿缓存里的旧图，后端不用（换照片后文件名会变）
    v: str = "",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    student = get_student(db, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="学生不存在")
    _ensure_can_view(user, student)
    # 实地采集照片不在班委的常规权限里。管理员、本人，以及拿到完整档案授权的人除外
    if type == "on_site" and not (
        is_admin(user)
        or is_own_record(user, student)
        or has_full_archive_access(db, user, student)
    ):
        raise HTTPException(status_code=403, detail="需先申请查看完整档案，并经管理员同意")
    return _serve_photo(student, type)


def _serve_photo(student: Student, photo_type: str) -> FileResponse:
    """返回照片文件；路径只取数据库字段中的文件名，杜绝路径穿越"""
    # 字段名走 PHOTO_FIELDS 字典，三种照片共用这一个出口
    field = getattr(student, _photo_field(photo_type))
    if not field:
        raise HTTPException(status_code=404, detail="照片不存在")

    # 两种 404 分开报：字段是空的、和文件丢了，排查方向完全不同
    if not photo_path(field).exists():
        raise HTTPException(status_code=404, detail="照片文件丢失")

    # 可以缓存一年：URL 里带 v=文件名 版本号（见 getPhotoUrl），换照片后文件名变、
    # 地址跟着变。缓存的其余取舍（media_type / private / 不标 immutable）见
    # student_photo_service.photo_response
    return photo_response(field)


@router.get("/{student_id}", response_model=StudentResponse, summary="学生详情")
def read_student(
    student_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    student = get_student(db, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="学生不存在")
    _ensure_can_view(user, student)
    return student_response(
        student,
        user.role or "student",
        is_self=is_own_record(user, student),
        archive_access=has_full_archive_access(db, user, student),
    )


@router.post("", response_model=StudentCreateResponse, summary="新增学生（仅管理员）")
def create_student_api(
    student: StudentCreate,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """新增学生，并同步给他开一个登录账号

    密码规则与批量建号（`scripts/init_users.py`）完全一致，共用 `default_password`：
    身份证号后 6 位；还没有身份证号的新生（刚入学常见）退化成学号后 6 位 ——
    那种情况下接口会把明文回带，因为学号后 6 位本来就不是秘密，回带是为了让
    管理员知道要单独提醒谁去改密。账号建成即带「首次登录必须改密」标记。

    注意：管理员事后补录身份证号**不会**改动已设的密码 —— 密码只在建号、
    重置这两个时点确定，避免改个资料就把人的密码悄悄换掉。
    """
    student.student_no = (student.student_no or "").strip()
    student.name = (student.name or "").strip()
    if not student.student_no or not student.name:
        raise HTTPException(status_code=400, detail="学号和姓名不能为空")
    if get_student_by_no(db, student.student_no):
        raise HTTPException(status_code=400, detail="学号已存在")
    # 域外账号可能正占着这个登录名，那会建出一个重名账号
    if db.query(User).filter(User.student_no == student.student_no).first():
        raise HTTPException(status_code=400, detail="该学号已被域外账号占用，请先处理那个账号")

    # 学生和账号在同一个事务里提交，不会出现「学生建好了、账号没建上」
    created = create_student(db, student, commit=False)
    password, is_fallback = create_account_for(db, created)
    log_operation(
        db, user, "新增学生", target=f"{created.student_no} {created.name}",
        detail="已开通登录账号" + ("（无身份证号，密码为学号后6位）" if is_fallback else ""),
        ip=ip,
    )
    db.commit()
    reconcile_archive_accounts()
    return StudentCreateResponse(
        message="新增成功，登录账号已开通，首次登录需修改密码",
        student=student_response(created, user.role or "student"),
        password=password if is_fallback else None,
        fallback=is_fallback,
    )


@router.put("/{student_id}", response_model=StudentResponse, summary="更新学生信息")
async def update_student_api(
    student_id: int,
    student_data: str = Form("", description="学生信息 JSON 字符串"),
    remark_new_attachments: list[UploadFile] = File(
        default=[], description="备注新增附件，单次最多 3 个"
    ),
    remark_keep_attachments: str = Form(
        "", description="保留的原备注附件下标（JSON 数组，如 [0,2]）"
    ),
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """管理员可改所有字段；班委只能改备注和附件，其余的字段静静忽略（不是报错）

    请求体用 multipart/form-data，原因是备注要支持附件上传：
    - student_data：JSON 字符串，字段与 StudentUpdate 一致；空串表示只改附件
    - remark_new_attachments：本次新增的备注附件（最多 3 个）
    - remark_keep_attachments：要保留的原附件下标 JSON 数组（空=全部保留）
    """
    current = get_student(db, student_id)
    if not current:
        raise HTTPException(status_code=404, detail="学生不存在")

    # 解析学生信息 JSON
    if student_data.strip():
        try:
            student_dict = json.loads(student_data)
        except (json.JSONDecodeError, TypeError):
            raise HTTPException(status_code=400, detail="student_data 格式错误")
        student = StudentUpdate(**student_dict)
    else:
        student = StudentUpdate()

    # 学号就是登录账号：改了它，这个学生立刻登不上，请假/反馈里存的学号也对不上号。
    # 前端那个输入框是灰的，这里是防手敲和防旧版前端
    if student.student_no and student.student_no != current.student_no:
        raise HTTPException(status_code=400, detail="学号不能修改；确实要换号，请删除后重新新增")

    allowed = None if user.role == "admin" else COMMITTEE_EDITABLE_FIELDS
    fields = student.model_dump(exclude_unset=True)
    if allowed is not None:
        fields = {k: v for k, v in fields.items() if k in allowed}
    # 旧值必须赶在 update_student 之前取：它是就地改的对象，改完就只剩新值了
    before = {k: getattr(current, k, None) for k in fields}

    # ---------- 处理备注附件 ----------
    # 只有当 allowed 允许改 remark_attachments（班委）或管理员时才处理
    handle_attachments = allowed is None or "remark_attachments" in allowed
    final_attachments = None
    removed_files = []  # 被移除的旧附件文件路径，commit 成功后删除
    saved_new_files = []  # 已存的新附件路径，失败时回滚

    if handle_attachments and (remark_new_attachments or remark_keep_attachments.strip()):
        old_items = _parse_remark_attachments(current)

        # 解析要保留的旧附件下标
        keep_indices = set()
        if remark_keep_attachments.strip():
            try:
                keep_indices = set(int(x) for x in json.loads(remark_keep_attachments))
            except (ValueError, TypeError, json.JSONDecodeError):
                raise HTTPException(status_code=400, detail="remark_keep_attachments 格式错误")
        else:
            # 不传表示全部保留
            keep_indices = set(range(len(old_items)))

        kept = [old_items[i] for i in sorted(keep_indices) if 0 <= i < len(old_items)]

        # 校验：新增附件数不超过单次上限
        if len(remark_new_attachments) > MAX_REMARK_NEW_ATTACHMENTS:
            raise HTTPException(
                status_code=400,
                detail=f"单次最多新增 {MAX_REMARK_NEW_ATTACHMENTS} 个备注附件",
            )

        # 校验：总附件数不超过上限
        if len(kept) + len(remark_new_attachments) > MAX_REMARK_ATTACHMENTS_TOTAL:
            raise HTTPException(
                status_code=400,
                detail=f"备注附件总共最多 {MAX_REMARK_ATTACHMENTS_TOTAL} 个"
                       f"（当前保留 {len(kept)} 个，新增 {len(remark_new_attachments)} 个）",
            )

        # 保存新附件
        new_meta = []
        for f in remark_new_attachments:
            if not f.filename:
                raise HTTPException(status_code=400, detail="附件文件名不能为空")
            safe_name = _safe_remark_attach_name(f.filename)
            file_content = await f.read()
            if len(file_content) > MAX_REMARK_ATTACH_SIZE:
                # 回滚已存的
                for p in saved_new_files:
                    try:
                        p.unlink()
                    except OSError:
                        pass
                raise HTTPException(
                    status_code=400,
                    detail=f"附件「{f.filename}」超过 {MAX_REMARK_ATTACH_SIZE // 1024 // 1024}MB",
                )
            save_path = REMARK_ATTACH_DIR / safe_name
            with open(save_path, "wb") as fp:
                fp.write(file_content)
            saved_new_files.append(save_path)
            new_meta.append({
                "file": safe_name,
                "name": f.filename,
                "size": len(file_content),
            })

        # 最终附件列表
        final_attachments = kept + new_meta

        # 收集被移除的旧附件，commit 成功后删除
        removed_indices = set(range(len(old_items))) - keep_indices
        for i in removed_indices:
            store_name = old_items[i].get("file", "")
            if store_name:
                p = REMARK_ATTACH_DIR / Path(store_name).name
                if p.exists():
                    removed_files.append(p)

    # commit=False：字段改动和下面那条操作日志要在同一个事务里提交
    updated = update_student(db, student_id, student, allowed_fields=allowed, commit=False)
    if not updated:
        # 回滚新附件文件
        for p in saved_new_files:
            try:
                p.unlink()
            except OSError:
                pass
        raise HTTPException(status_code=404, detail="学生不存在")

    # 附件变更单独处理：remark_attachments 不在 StudentUpdate schema 里，
    # update_student 不会碰它，所以手动 setattr，最后和字段、日志一起提交。
    #
    # 注意：先把旧附件快照存下来再改 updated，因为 current 和 updated 是同一个
    # session 里的同一条记录（SQLAlchemy identity map），setattr 会把 current 也
    # 改掉 —— 后读 current.remark_attachments 拿到的就是新值，日志就变成 1→1 了。
    attach_changed = False
    old_attach_items = _parse_remark_attachments(current)
    if final_attachments is not None:
        new_value = json.dumps(final_attachments, ensure_ascii=False) if final_attachments else ""
        if (current.remark_attachments or "") != new_value:
            updated.remark_attachments = new_value
            attach_changed = True

    # 前端保存时整个表单都会提交上来，所以不能照单全收 —— 这里只留真正变了的字段，
    # 详情长成「备注：无 → 走读」。一个字段都没变就不记，省得日志里全是空动作。
    # 注意：remark_attachments 不能放进 fields 里 —— 它是 JSON 字符串，直接 dump 进
    # describe_changes 会把整串 JSON 塞进日志（又长又含内部 UUID 存盘名），附件变化
    # 由下面那段人话描述单独记。
    detail = describe_changes(before, fields)
    # 附件变化也加到日志里：只说数量和文件名，不说内部存盘名 / 文件大小
    if attach_changed:
        old_items = old_attach_items
        new_items = final_attachments or []
        old_names = {a.get("name", "") for a in old_items}
        new_names = {a.get("name", "") for a in new_items}
        added = sorted(new_names - old_names)
        removed = sorted(old_names - new_names)
        parts = []
        if added:
            parts.append("新增 " + "、".join(added))
        if removed:
            parts.append("删除 " + "、".join(removed))
        attach_part = (
            f"备注附件：{len(old_items)} 个 → {len(new_items)} 个"
            + (f"（{'; '.join(parts)}）" if parts else "")
        )
        detail = detail + ("；" if detail else "") + attach_part

    if detail:
        log_operation(
            db, user, "修改学生信息", target=f"{updated.student_no} {updated.name}",
            detail=detail, ip=ip,
        )
    league_changed = (
        "political_status" in fields
        and before.get("political_status") != updated.political_status
    )

    # 字段、附件、日志一次提交（update_student 是 commit=False 进来的）。
    # 这个提交一度被包在 if attach_changed 里 —— 学生字段倒是 update_student
    # 自己 commit 了，日志却只是 add 进 session，请求结束 get_db 关会话时被
    # 回滚，于是「只改字段、不动附件」（最常见的那种）一条日志都没留下。
    db.commit()
    if attach_changed:
        db.refresh(updated)
    if league_changed:
        # 团员身份直接决定“支部空间”是否出现在云盘和是否可读写。
        reconcile_archive_accounts()

    # 提交成功后删被移除的旧附件
    for p in removed_files:
        try:
            p.unlink()
        except OSError:
            pass

    # 不能直接返回 ORM 对象：response_model 会把它整条序列化出去，
    # 班委改备注时就能顺带拿到身份证号等被隐藏的字段
    return student_response(
        updated,
        user.role or "student",
        is_self=is_own_record(user, updated),
        archive_access=has_full_archive_access(db, user, updated),
    )


# ---------- 备注附件下载 ----------
@router.get("/{student_id}/remark-attachments/{index}", summary="下载备注附件")
def download_remark_attachment(
    student_id: int,
    index: int,
    download: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """按学生 id 和附件下标下载备注附件

    权限：班委及以上能看所有人的；普通学生只能看自己的（与备注字段一致）。
    是 PDF 就盖隐写水印（来源码 sra，file_id 指向 students.id），令牌记的是「谁取走的」；
    图片等非 PDF 按原字节发，一个字节都不动。
    """
    student = get_student(db, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="学生不存在")
    _ensure_can_view(user, student)

    items = _parse_remark_attachments(student)
    if index < 0 or index >= len(items):
        raise HTTPException(status_code=404, detail="附件不存在")

    item = items[index]
    store_name = item.get("file", "")
    # 防路径穿越：只取文件名部分
    safe_name = Path(store_name).name
    file_path = REMARK_ATTACH_DIR / safe_name
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="附件文件不存在")

    display_name = item.get("name", safe_name)
    # 备注附件里可能有 PDF（证明材料复印件之类），出系统时一律留痕：
    # 令牌记「谁取走的」，file_id 挂在学生身上（来源码 sra）
    # 预览与下载分开记：前端默认走预览（inline），点「下载」才带 download=true
    log_user_file_access(
        db, user, source="student_remark", file_id=student.id,
        file_title=f"{student.name}的备注附件：{display_name}",
        action="download" if download else "view", ip=ip,
    )
    db.commit()
    return watermarked_download_response(
        file_path,
        media_type=guess_media_type(display_name, safe_name),
        filename=display_name,
        token=make_watermark_token(
            student.id, user.student_no, source=TOKEN_SOURCE_STUDENT_REMARK,
        ),
        disposition="attachment" if download else "inline",
    )


@router.get(
    "/{student_id}/remark-attachments/{index}/hash",
    response_model=FileHashResponse,
    summary="备注附件哈希（仅非水印文件）",
)
def remark_attachment_hash(
    student_id: int,
    index: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """权限同下载；PDF 下载时会盖水印，不提供哈希"""
    student = get_student(db, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="学生不存在")
    _ensure_can_view(user, student)
    items = _parse_remark_attachments(student)
    if index < 0 or index >= len(items):
        raise HTTPException(status_code=404, detail="附件不存在")
    item = items[index]
    store_name = item.get("file", "")
    safe_name = Path(store_name).name
    file_path = REMARK_ATTACH_DIR / safe_name
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="附件文件不存在")
    display_name = item.get("name", safe_name)
    ensure_stable_download(display_name, safe_name)
    return file_hash_payload(file_path, display_name)


@router.delete("/{student_id}", summary="删除学生（仅管理员）")
def delete_student_api(
    student_id: int,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """删除学生，连同他的登录账号、办件记录和照片文件一起清掉

    两道闸：
    1. 不能删当前登录的账号 —— 管理员本人也是学生，删了就没人管这个系统了
    2. 还有待处理的申请时拒绝（请假 / 信息修改 / 证明开具 / 电动车通行证）——
       否则班委点「通过」会撞上「学生不存在」，那些待办也没法收尾了

    已审核过的请假、反馈、修改申请**原样保留**：它们存的是姓名学号的快照，
    不依赖学生表，属于历史记录，不该因为删人而消失。

    证明和通行证不一样：它们挂的是学生主键、没有姓名快照，留着既查不出是谁开的、
    又要撞 NOT NULL 外键，所以跟着学生一起删（见 student_service.delete_student），
    占用的附件和成品文件也一并清掉。
    """
    student = get_student(db, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="学生不存在")
    if student.student_no == user.student_no:
        raise HTTPException(status_code=400, detail="不能删除当前登录的账号")

    pending = _pending_blockers(db, student)
    if pending:
        raise HTTPException(
            status_code=400,
            detail="该生还有" + "、".join(pending) + "，请先在「审核审批」里处理完再删除",
        )

    # 先取出后面要用的值：删除并 commit 之后再访问属性会报 ObjectDeletedError
    target = f"{student.student_no} {student.name}"
    photo_names = [
        student.gaokao_photo, student.on_site_photo, student.id_photo, student.sign_photo,
    ]
    # 办件文件也必须在删记录**之前**收集 —— 记录一没就查不出文件名了
    request_files = certificate_files(db, student_id) + submission_files(db, student_id) + ev_pass_files(db, student_id)
    # 备注附件文件也一起收集
    remark_files = [
        REMARK_ATTACH_DIR / Path(item.get("file", "")).name
        for item in _parse_remark_attachments(student)
        if item.get("file")
    ]

    # 账号和推送订阅跟着学生走：人没了就别再留着账号，也别再往下推
    db.query(PushSubscription).filter(PushSubscription.student_no == student.student_no).delete()
    db.query(User).filter(User.student_no == student.student_no).delete()
    delete_student(db, student_id, commit=False)
    log_operation(db, user, "删除学生", target=target, detail="已注销登录账号", ip=ip)
    db.commit()
    reconcile_archive_accounts()

    # 提交成功后再删文件，中途失败也不会两头空
    for name in photo_names:
        remove_photo(name)
    _remove_files(request_files)
    _remove_files(remark_files)
    return {"message": "删除成功"}


@router.post("/{student_id}/photo", summary="上传/替换学生照片（仅管理员）")
def upload_student_photo(
    student_id: int,
    file: UploadFile = File(..., description="照片文件"),
    type: str = Query("gaokao", description="gaokao=高考照片, on_site=实地采集, id=自备证件照"),
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """传新照片就换掉旧的；旧文件在提交成功之后才删"""
    field = _photo_field(type)
    student = get_student(db, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="学生不存在")

    old_name = getattr(student, field)
    new_name = _save_photo_or_400(file)
    setattr(student, field, new_name)
    log_operation(
        db, user, "更新学生照片", target=f"{student.student_no} {student.name}",
        # 名字从 PHOTO_TYPE_LABELS 取，别写「是 gaokao 吗？不是就当实地采集」——
        # 加了自备证件照之后，那个三元把 id 也记成了「实地采集照片」
        detail=PHOTO_TYPE_LABELS[type], ip=ip,
    )
    try:
        db.commit()
    except Exception:
        db.rollback()
        remove_photo(new_name)
        raise
    # 只有真的换了才删旧文件：文件名变了，旧图不会再被任何地方引用
    remove_photo(old_name)
    return {"message": "照片已更新", "photo": new_name}


@router.delete("/{student_id}/photo", summary="删除学生照片（仅管理员）")
def delete_student_photo(
    student_id: int,
    type: str = Query("gaokao", description="gaokao=高考照片, on_site=实地采集, id=自备证件照"),
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    field = _photo_field(type)
    student = get_student(db, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="学生不存在")

    old_name = getattr(student, field)
    if not old_name:
        return {"message": "本来就没有照片"}

    setattr(student, field, None)
    log_operation(
        db, user, "删除学生照片", target=f"{student.student_no} {student.name}",
        detail=PHOTO_TYPE_LABELS[type], ip=ip,
    )
    db.commit()
    remove_photo(old_name)
    return {"message": "照片已删除"}



# ---------- Excel 批量导入（仅管理员） ----------

# Excel 导入单文件大小上限 20MB
# Excel 导入使用独立的 20MB 上限
_MAX_IMPORT_SIZE = 20 * 1024 * 1024
_ALLOWED_IMPORT_EXT = {".xlsx"}


@router.post("/import/preview", response_model=ImportPreviewResponse,
             summary="解析 Excel 并预览（仅管理员，不写库）")
async def import_preview(
    file: UploadFile = File(..., description="Excel 文件"),
    sheet_name: str | None = Query(None, description="工作表名，留空自动选「全部信息」或第一张"),
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
):
    """上传 Excel，解析后返回预览统计（不写库、不写照片文件）

    返回里带一个 token，确认导入时再传回来。token 对应服务端临时文件，10 分钟过期。
    """
    # 扩展名校验
    ext = Path(file.filename or "").suffix.lower()
    if ext not in _ALLOWED_IMPORT_EXT:
        allowed = " / ".join(sorted(e.lstrip(".") for e in _ALLOWED_IMPORT_EXT))
        raise HTTPException(status_code=400, detail=f"只支持 {allowed} 格式")

    # 大小校验（先全读进来，Excel 不会太大）
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="文件不能为空")
    if len(content) > _MAX_IMPORT_SIZE:
        raise HTTPException(status_code=400, detail=f"文件不能超过 {_MAX_IMPORT_SIZE // 1024 // 1024}MB")

    try:
        preview = parse_excel(content, sheet_name=sheet_name, db=db)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        # Excel 格式损坏之类的
        raise HTTPException(status_code=400, detail=f"解析失败：{e}")

    # 把预览存成临时文件，返回 token
    token = save_preview(preview)

    result = preview.to_public()
    result["token"] = token
    return ImportPreviewResponse(**result)


@router.post("/import/preview/token", response_model=ImportPreviewResponse,
             summary="用 token 重新取预览（仅管理员）", include_in_schema=False)
def import_preview_by_token(
    token: str = Query(..., description="预览令牌"),
    _: User = Depends(admin_required),
):
    """前端切换工作表后，或者想再看一眼预览时，调这个不用重新上传。"""
    preview = load_preview(token)
    if not preview:
        raise HTTPException(status_code=404, detail="预览已过期或不存在，请重新上传")
    return ImportPreviewResponse(**preview.to_public())


@router.post("/import", response_model=ImportResultResponse,
             summary="确认导入（仅管理员）")
def import_excel_confirm(
    body: ImportConfirmRequest,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """根据预览令牌，真正把数据写入数据库

    覆盖规则：学号已存在的学生，只更新 students 表字段，不动账号密码/角色/冻结状态/推送订阅。
    学号被域外账号占用的行，在预览阶段就跳过了，不会到这里。
    """
    preview = load_preview(body.token)
    if not preview:
        raise HTTPException(status_code=404, detail="预览已过期或不存在，请重新上传")

    try:
        result = import_students(db, preview, user, ip)
        reconcile_archive_accounts()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"导入失败：{e}")
    finally:
        # 不管成功失败，用完就清掉预览缓存
        try:
            from pathlib import Path as _P
            import tempfile as _T
            (_P(_T.gettempdir()) / "class-oa-import-preview" / f"preview_{body.token}.json").unlink(missing_ok=True)
        except Exception:
            pass

    message = (
        f"导入完成：新增 {result['created']} 人，"
        f"覆盖 {result['updated']} 人，"
        f"跳过 {result['skipped']} 行"
    )
    return ImportResultResponse(
        created=result["created"],
        updated=result["updated"],
        skipped=result["skipped"],
        warnings=result["warnings"],
        message=message,
    )


# ---------- 照片批量导入（zip，仅管理员） ----------

# zip 包大小上限。单张照片 10MB 封顶、一个班几十人，正常远到不了这个数；
# 真到了说明该分几次传。照片压缩包使用独立的 60MB 上限
_MAX_PHOTO_ZIP_SIZE = 60 * 1024 * 1024


@router.post("/photos/import/preview", response_model=PhotoZipPreviewResponse,
             summary="解析照片 zip 并预览（仅管理员，不写库）")
async def photo_zip_preview(
    file: UploadFile = File(..., description="zip 压缩包"),
    photo_type: str = Query(
        ..., description="gaokao=高考照片, on_site=实地采集, id=自备证件照, sign=签字图"),
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
):
    """上传 zip，逐张判断这张是谁的照片（不写库、不写文件）

    返回里带一个 token，确认导入时连同 photo_type 一起传回来。
    """
    _check_import_type(photo_type)  # 非法类型在这里就被拒了

    ext = Path(file.filename or "").suffix.lower()
    if ext != ".zip":
        raise HTTPException(status_code=400, detail="只支持 .zip 压缩包")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="文件不能为空")
    if len(content) > _MAX_PHOTO_ZIP_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"压缩包不能超过 {_MAX_PHOTO_ZIP_SIZE // 1024 // 1024}MB",
        )

    students = db.query(Student).all()
    try:
        result = preview_photo_zip(content, students, photo_type)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    token = save_zip(content, photo_type)
    return PhotoZipPreviewResponse(token=token, photo_type=photo_type, **result)


@router.post("/photos/import", response_model=PhotoZipResultResponse,
             summary="确认导入照片（仅管理员）")
def photo_zip_confirm(
    body: PhotoZipConfirmRequest,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """按预览令牌真正落盘并写库

    覆盖与否由这次请求的 overwrite 决定，不在预览阶段定 —— 预览时用户还没做选择。
    """
    _check_import_type(body.photo_type)

    content = load_zip(body.token, body.photo_type)
    if not content:
        raise HTTPException(status_code=404, detail="预览已过期或不存在，请重新上传")

    students = db.query(Student).all()
    try:
        result = apply_photo_zip(
            db, content, students, body.photo_type,
            overwrite=body.overwrite, manual=body.manual, operator=user, ip=ip,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        # 用完就删，不用等 TTL。失败也一样删 —— 用户得重新上传
        drop_zip(body.token, body.photo_type)

    return PhotoZipResultResponse(**result)


@router.post("/batch-delete", summary="批量删除学生（仅管理员）")
def delete_students_batch(
    data: BatchDeleteRequest,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """批量删除学生：能删就删，不能删的返回理由

    逐条判断，互不影响：删自己、有待处理的申请、学生不存在都算失败。
    返回 { success, failed: [{student_no, name, reason}], message }。

    历史记录（已审核的请假/反馈/改信息申请）原样保留，跟单条删除一致；
    证明/通行证的申请挂的是学生主键、没存姓名快照，留不住，跟着学生一起删
    （占用的磁盘文件也一并清掉）。
    """
    ids = list(dict.fromkeys(data.ids))  # 去重，保持顺序
    if not ids:
        raise HTTPException(status_code=400, detail="请先选择要删除的学生")
    if len(ids) > 100:
        raise HTTPException(status_code=400, detail="一次最多删除 100 人")

    students = {s.id: s for s in db.query(Student).filter(Student.id.in_(ids)).all()}

    success_count = 0
    failed_list: list[dict] = []
    deleted_photos: list[str] = []
    deleted_files: list[Path] = []
    deleted_nos: list[str] = []
    deleted_names: list[str] = []

    for sid in ids:
        s = students.get(sid)
        if not s:
            failed_list.append({"student_no": "", "name": "", "reason": "学生不存在"})
            continue

        # 第一道闸：不能删自己
        if s.student_no == user.student_no:
            failed_list.append({
                "student_no": s.student_no, "name": s.name,
                "reason": "不能删除当前登录的账号",
            })
            continue

        # 第二道闸：有待处理的申请（请假 / 信息修改 / 证明 / 通行证）
        pending = _pending_blockers(db, s)
        if pending:
            failed_list.append({
                "student_no": s.student_no, "name": s.name,
                "reason": "、".join(pending),
            })
            continue

        # 收集照片和办件文件，commit 成功后再删
        if s.gaokao_photo:
            deleted_photos.append(s.gaokao_photo)
        if s.on_site_photo:
            deleted_photos.append(s.on_site_photo)
        if s.id_photo:
            deleted_photos.append(s.id_photo)
        if s.sign_photo:
            deleted_photos.append(s.sign_photo)
        # 办件文件也必须在删记录**之前**收集 —— 记录一没就查不出文件名了
        deleted_files += certificate_files(db, s.id) + submission_files(db, s.id) + ev_pass_files(db, s.id)
        # 备注附件也一起收集
        for item in _parse_remark_attachments(s):
            if item.get("file"):
                deleted_files.append(REMARK_ATTACH_DIR / Path(item["file"]).name)
        deleted_nos.append(s.student_no)
        deleted_names.append(s.name)

        # 删账号、推送订阅、学生行（delete_student 里会连带删掉办件记录）
        db.query(PushSubscription).filter(PushSubscription.student_no == s.student_no).delete()
        db.query(User).filter(User.student_no == s.student_no).delete()
        delete_student(db, s.id, commit=False)
        success_count += 1

    # 记一条操作日志（只覆盖成功删除的人）
    if deleted_nos:
        target = f"{deleted_nos[0]} {deleted_names[0]} 等{len(deleted_nos)}人"
        log_operation(
            db, user, "删除学生",
            target=target,
            detail=(
                f"批量删除 {len(deleted_nos)} 人"
                + (f"，{len(failed_list)} 人未删除" if failed_list else "")
            ),
            ip=ip,
            target_student_nos=deleted_nos,
        )

    db.commit()
    reconcile_archive_accounts()

    # 提交成功后删文件
    for name in deleted_photos:
        remove_photo(name)
    _remove_files(deleted_files)

    return {
        "success": success_count,
        "failed": failed_list,
        "message": (
            f"已删除 {success_count} 人"
            + (f"，{len(failed_list)} 人未删除" if failed_list else "")
        ),
    }
