"""学生信息导出申请

班委提交 → 管理员审核 → 通过后生成文件 → 下载。

两种导出类型：
- excel_list：名单 Excel，可选字段
- pdf_individual：个人信息表 PDF（每人一份，打包 zip）

PDF 自动打不可见水印，溯源是谁导出的。
"""

import json
import os
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import desc
from sqlalchemy.orm import Session

from ..config import BASE_DIR
from ..utils.file_digest import file_hash_payload
from ..database import get_db
from ..models import ExportRequest, Student, User
from ..schemas.file_hash import FileHashResponse
from ..schemas.export import (
    ExportDetailField,
    ExportRequestCreate,
    ExportRequestDetailResponse,
    ExportRequestListResponse,
    ExportRequestResponse,
    ExportRejectRequest,
    ExportTargetStudent,
)
from ..services import (
    TOKEN_SOURCE_EXPORT,
    log_operation,
    log_user_file_access,
    make_watermark_token,
    notify,
    recipients,
    scope_label,
    settle_topic,
)
from ..schemas.student import COMMITTEE_VISIBLE_FIELDS
from ..services.user_service import account_name
from ..services.list_filters import created_between, keyword_like
from ..services.export_service import (
    ALL_PHOTO_FIELDS,
    DEFAULT_FIELDS,
    EXPORT_PHOTO_LABELS,
    FIELD_MAP,
    SIGN_PHOTO,
    generate_excel,
    generate_individual_pdfs,
    generate_photo_zip,
    get_default_fields,
    get_field_groups,
    resolve_students,
)
from .deps import admin_required, committee_required, get_client_ip, get_current_user

router = APIRouter(prefix="/api/export-requests", tags=["学生信息导出"])

# 导出文件存放目录
EXPORT_DIR = Path(os.environ.get("EXPORT_DIR") or (BASE_DIR / "data" / "exports"))
EXPORT_DIR.mkdir(parents=True, exist_ok=True)

# 学生照片目录（PDF 里要嵌入照片）
from ..services.student_import_service import PHOTO_DIR as PHOTOS_DIR

# 审批人角色：只有管理员能批
APPROVER_ROLES = ["admin"]

# 导出类型常量
TYPE_EXCEL = "excel_list"
TYPE_PDF = "pdf_individual"
TYPE_PHOTO = "photo_zip"

# 允许的导出类型
ALLOWED_TYPES = {TYPE_EXCEL, TYPE_PDF, TYPE_PHOTO}
ALLOWED_SCOPES = {"all", "filtered", "selected", "id_range"}

# 个人信息表可以「带不带」的四栏。顺序就是界面上勾选的顺序
PDF_SECTIONS = {
    "attendance": "考勤记录",
    "dockets": "办件记录",
    "grades": "成绩记录",
    "remark": "备注",
}
# 默认只带备注：备注是班委内部记的事，基本人人都要；
# 考勤/办件/成绩属于「额外要一份」，不勾就不印
DEFAULT_PDF_SECTIONS = ["remark"]


def _normalize_sections(raw) -> list[str]:
    """清洗申请里的栏位：去重、丢掉不认识的值、按固定顺序排

    顺序由 PDF_SECTIONS 决定而不是申请人传的顺序 —— 纸面上第几栏是固定的，
    勾选顺序不该影响版面。空列表是**合法**的（只出登记信息，不要任何附加栏）。
    """
    chosen = {s for s in (raw or []) if s in PDF_SECTIONS}
    return [key for key in PDF_SECTIONS if key in chosen]


def _pdf_sections(req: ExportRequest) -> list[str]:
    """读出这份申请勾了哪几栏

    **空串表示「补这个字段之前的老申请」**：那时候个人信息表固定带考勤、办件、
    成绩、备注四样（现在的默认是只带备注）。按新默认解释历史记录会让审批人以为
    申请人当年只拿了备注 —— 所以空串一律按「四栏全带」还原，落库值不动。
    """
    if not req.pdf_sections:
        return list(PDF_SECTIONS) if req.export_type == TYPE_PDF else []
    try:
        values = json.loads(req.pdf_sections)
    except (json.JSONDecodeError, TypeError):
        return []
    return _normalize_sections(values if isinstance(values, list) else [])


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

EXPORT_DOWNLOAD_HOURS = 24


def _expires_at(req: ExportRequest) -> datetime | None:
    """批准后 24 小时；老记录没有 reviewed_at 时从创建时间算"""
    base = req.reviewed_at or req.created_at
    return base + timedelta(hours=EXPORT_DOWNLOAD_HOURS) if base else None


def _is_expired(req: ExportRequest) -> bool:
    expires = _expires_at(req)
    return bool(
        expires
        and req.status in ("generated", "approved")
        and datetime.now() > expires
    )


def _to_response(req: ExportRequest) -> ExportRequestResponse:
    """模型转响应 Schema"""
    scope_param = None
    if req.scope_param:
        try:
            scope_param = json.loads(req.scope_param)
        except (json.JSONDecodeError, TypeError):
            scope_param = None

    fields = None
    if req.fields:
        try:
            fields = json.loads(req.fields)
        except (json.JSONDecodeError, TypeError):
            fields = None

    sections = _pdf_sections(req)

    return ExportRequestResponse(
        id=req.id,
        student_id=req.student_id,
        student_no=req.student_no,
        student_name=req.student_name,
        export_type=req.export_type,
        scope_type=req.scope_type,
        scope_param=scope_param,
        fields=fields,
        photo_types=fields if req.export_type == TYPE_PHOTO else None,
        pdf_sections=sections or None,
        pdf_section_labels=[PDF_SECTIONS[s] for s in sections] or None,
        reason=(req.reason or "").strip() or None,
        file_original_name=req.file_original_name or None,
        status=req.status,
        reviewer_name=req.reviewer_name or None,
        reviewer_no=req.reviewer_no or None,
        reject_reason=req.reject_reason or None,
        reviewed_at=req.reviewed_at,
        expires_at=_expires_at(req),
        is_expired=_is_expired(req),
        error_msg=req.error_msg or None,
        created_at=req.created_at,
    )


def _display_name_for_type(export_type: str) -> str:
    return {
        "excel_list": "学生名单",
        "pdf_individual": "个人信息表",
        TYPE_PHOTO: "学生照片",
    }.get(export_type, "导出文件")


def _log_target(students: list[Student]) -> tuple[str, list[str]]:
    """操作日志的对象展示名 + 全部学号

    一条日志写「第一人 等N人」，日志列表才不会被几十条同源记录刷屏；
    全部学号另外存进 target_student_nos，每个人查自己的「被操作记录」又都查得到。
    """
    if not students:
        return "无匹配学生", []
    first = students[0]
    return f"{first.student_no} {first.name}等{len(students)}人", [s.student_no for s in students]


def _log_detail(
    export_type: str, scope_type: str, count: int, fields: list[str] | None,
    sections: list[str] | None = None,
) -> str:
    """日志里的「导出了什么」

    学生范围和信息范围分开写：个人信息表没有选字段这一步，信息范围恒为「全部档案」，
    但**带不带考勤/办件/成绩/备注是申请人勾的**，要写清楚 —— 事后查「他导出的那份
    里到底有没有考勤」就靠这条日志。
    """
    parts = [f"学生范围：{scope_label(scope_type, count)}"]
    if export_type == TYPE_PDF:
        parts.append("信息范围：全部档案")
        labels = [PDF_SECTIONS[s] for s in (sections or [])]
        parts.append("附带：" + ("、".join(labels) if labels else "无"))
    elif export_type == TYPE_PHOTO:
        labels = [EXPORT_PHOTO_LABELS.get(f, f) for f in (fields or ALL_PHOTO_FIELDS)]
        parts.append("照片范围：" + "、".join(labels))
    else:
        labels = [FIELD_MAP.get(f, {}).get("label", f) for f in (fields or DEFAULT_FIELDS)]
        parts.append("信息范围：" + "、".join(labels))
    return f"{_display_name_for_type(export_type)}，" + "，".join(parts)


def _generate_and_save(req: ExportRequest, db: Session) -> None:
    """生成导出文件并存盘，更新 request 状态。

    审批通过时调用。班级体量小（几十人），同步生成即可，不用异步。
    """
    try:
        scope_param = json.loads(req.scope_param) if req.scope_param else None
        students = resolve_students(db, req.scope_type, scope_param)
        if not students:
            req.status = "failed"
            req.error_msg = "没有符合条件的学生"
            db.commit()
            return

        # 水印 token：file_id 用导出申请 ID，来源标 exp —— 公告和导出申请
        # 的 id 各自编号会撞号，不标来源的话溯源报告会指到别的文件上
        token = make_watermark_token(req.id, req.student_no, source=TOKEN_SOURCE_EXPORT)

        if req.export_type == TYPE_EXCEL:
            fields = json.loads(req.fields) if req.fields else DEFAULT_FIELDS
            # 过滤掉不在白名单里的
            fields = [f for f in fields if f in FIELD_MAP]
            if not fields:
                fields = DEFAULT_FIELDS
            content = generate_excel(students, fields)
            ext = "xlsx"
            mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

        elif req.export_type == TYPE_PDF:
            # 传 db 和勾选的栏：要带哪几栏（考勤/办件/成绩/备注）由申请人决定
            content = generate_individual_pdfs(
                students, PHOTOS_DIR, token, db=db, sections=_pdf_sections(req),
            )
            ext = "zip"
            mime = "application/zip"

        elif req.export_type == TYPE_PHOTO:
            photo_types = json.loads(req.fields) if req.fields else ALL_PHOTO_FIELDS
            photo_types = [p for p in photo_types if p in EXPORT_PHOTO_LABELS]
            content = generate_photo_zip(students, PHOTOS_DIR, photo_types)
            ext = "zip"
            mime = "application/zip"

        else:
            req.status = "failed"
            req.error_msg = f"未知导出类型：{req.export_type}"
            db.commit()
            return

        # 存盘
        fname = f"{req.export_type}_{req.id}_{int(datetime.now().timestamp())}_{uuid.uuid4().hex[:8]}.{ext}"
        (EXPORT_DIR / fname).write_bytes(content)

        # 文件名用中文，下载时用 RFC 5987 编码
        display = f"{_display_name_for_type(req.export_type)}_{datetime.now():%Y%m%d}.{ext}"

        req.file_name = fname
        req.file_original_name = display
        req.status = "generated"
        db.commit()

    except Exception as e:
        req.status = "failed"
        req.error_msg = str(e)[:500]
        db.commit()


# ---------------------------------------------------------------------------
# 字段元信息（前端用来渲染复选框）
# ---------------------------------------------------------------------------

@router.get("/field-groups", summary="导出字段分组（前端渲染用）")
def field_groups(_: User = Depends(committee_required)):
    return {
        "groups": get_field_groups(),
        "default_fields": get_default_fields(),
    }


# ---------------------------------------------------------------------------
# 学生 / 班委侧：提交申请、查我的申请、下载
# ---------------------------------------------------------------------------

@router.post("", response_model=ExportRequestResponse, summary="提交导出申请")
def create_request(
    body: ExportRequestCreate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(committee_required),
    ip: str = Depends(get_client_ip),
):
    if body.export_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=400, detail="不支持的导出类型")
    if body.scope_type not in ALLOWED_SCOPES:
        raise HTTPException(status_code=400, detail="不支持的范围类型")
    # 事由必填。schema 只卡了长度，几个空格也能过 —— 那种事由等于没写，
    # 审核人看到的是一行空白，还得回来问申请人
    if not (body.reason or "").strip():
        raise HTTPException(status_code=400, detail="请填写申请事由")
    photo_types = list(dict.fromkeys(body.photo_types or []))
    if body.export_type == TYPE_PHOTO:
        if not photo_types:
            raise HTTPException(status_code=400, detail="请至少选择一种照片")
        invalid = [p for p in photo_types if p not in EXPORT_PHOTO_LABELS]
        if invalid:
            raise HTTPException(status_code=400, detail=f"不支持的照片类型：{'、'.join(invalid)}")

    # 个人信息表带哪几栏。**不传 = 只带备注**（默认口径）；
    # 传了不认识的值直接拒，别静默丢掉让申请人以为勾上了
    sections: list[str] = []
    if body.export_type == TYPE_PDF:
        raw = body.pdf_sections if body.pdf_sections is not None else DEFAULT_PDF_SECTIONS
        invalid = [s for s in raw if s not in PDF_SECTIONS]
        if invalid:
            raise HTTPException(status_code=400, detail=f"不支持的包含项：{'、'.join(invalid)}")
        sections = _normalize_sections(raw)

    # 找对应的学生记录（拿名字）
    student = db.query(Student).filter(Student.student_no == user.student_no).first()

    admin = user.role == "admin"
    req = ExportRequest(
        student_id=student.id if student else None,
        student_no=user.student_no,
        student_name=student.name if student else user.display_name or user.student_no,
        export_type=body.export_type,
        scope_type=body.scope_type,
        scope_param=json.dumps(body.scope_param or {}, ensure_ascii=False),
        fields=(
            json.dumps(body.fields or [], ensure_ascii=False)
            if body.export_type == TYPE_EXCEL
            else json.dumps(photo_types, ensure_ascii=False)
            if body.export_type == TYPE_PHOTO else ""
        ),
        # 空列表也要落库成 "[]"：它表示「只要登记信息」，
        # 和「补字段之前的老申请」（空串，按四栏全带）不是一回事
        pdf_sections=(
            json.dumps(sections, ensure_ascii=False)
            if body.export_type == TYPE_PDF else ""
        ),
        # 事由去掉首尾空白再落库：整段空格等于没填
        reason=(body.reason or "").strip(),
        status="approved" if admin else "pending",
        reviewer_no=user.student_no if admin else "",
        reviewer_name=account_name(db, user) if admin else "",
        reviewed_at=datetime.now() if admin else None,
    )
    db.add(req)
    db.flush()

    # 管理员不需要自己审自己：提交后直接生成文件
    if admin:
        _generate_and_save(req, db)

    # 操作日志：记一条，但 target_student_nos 写入全部学号，
    # 这样操作日志列表不刷屏，每个人查被操作记录时又都能查到
    students = resolve_students(db, body.scope_type, body.scope_param)
    log_target, target_nos = _log_target(students)

    log_operation(
        db, user,
        "导出学生信息",
        log_target,
        _log_detail(
            body.export_type,
            body.scope_type,
            len(students),
            photo_types if body.export_type == TYPE_PHOTO else body.fields,
            sections,
        ),
        ip=ip,
        target_student_nos=target_nos,
    )

    # 班委提交才需要管理员审核；管理员自己的申请已经自动生成，不再打扰审批人
    if not admin:
        notify(
            db,
            background,
            recipients(db, roles=APPROVER_ROLES),
            "有新的导出申请待审核",
            f"{req.student_name} 申请导出{_display_name_for_type(body.export_type)}",
            level="timeSensitive",
            page="/review?tab=export",
            topic=f"export:{req.id}",
        )

    db.commit()
    db.refresh(req)
    return _to_response(req)


@router.get("/mine", response_model=ExportRequestListResponse, summary="我的导出申请")
def my_requests(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(committee_required),
):
    q = db.query(ExportRequest).filter(ExportRequest.student_no == user.student_no)
    total = q.count()
    items = (
        q.order_by(desc(ExportRequest.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {"total": total, "items": [_to_response(r) for r in items]}


@router.get(
    "/{req_id}/detail",
    response_model=ExportRequestDetailResponse,
    summary="导出申请详情（审批页用）",
)
def request_detail(
    req_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(admin_required),
):
    """审批前看清这次导出到底包含谁、导出哪些字段，以及是否越权"""
    req = db.query(ExportRequest).filter(ExportRequest.id == req_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="申请不存在")

    scope_param = json.loads(req.scope_param) if req.scope_param else None
    students = resolve_students(db, req.scope_type, scope_param)
    raw_fields = json.loads(req.fields) if req.fields else []
    if req.export_type == TYPE_EXCEL:
        raw_fields = [f for f in raw_fields if f in FIELD_MAP] or DEFAULT_FIELDS
        fields = [
            ExportDetailField(prop=f, label=FIELD_MAP[f]["label"])
            for f in raw_fields
        ]
        field_summary = "、".join(field.label for field in fields)
    elif req.export_type == TYPE_PHOTO:
        raw_fields = [f for f in raw_fields if f in EXPORT_PHOTO_LABELS] or ALL_PHOTO_FIELDS
        fields = [
            ExportDetailField(prop=f, label=EXPORT_PHOTO_LABELS[f])
            for f in raw_fields
        ]
        field_summary = "、".join(field.label for field in fields)
    else:
        raw_fields = list(FIELD_MAP)
        fields = []
        field_summary = "全部字段"

    # 个人信息表勾了哪几栏：审批人要据此判断这份表拿到了多少 ——
    # 带上成绩/考勤的那份比只带备注的那份敏感得多
    pdf_sections = [
        ExportDetailField(prop=s, label=PDF_SECTIONS[s])
        for s in _pdf_sections(req)
    ]

    # 只有班委导出别人时才会出现越权字段；管理员和只导自己的班委不提示。
    # 判断的是**申请人**的角色，不是当前查看审批页的管理员。
    applicant = (
        db.query(User).filter(User.student_no == req.student_no).first()
    )
    applicant_is_admin = bool(applicant and applicant.role == "admin")
    sensitive_fields = []
    if not applicant_is_admin and any(
        student.student_no != req.student_no for student in students
    ):
        if req.export_type == TYPE_PHOTO:
            candidates = [
                (f, EXPORT_PHOTO_LABELS[f])
                for f in raw_fields
                if f not in COMMITTEE_VISIBLE_FIELDS
            ]
        else:
            candidates = [
                (f, FIELD_MAP[f]["label"])
                for f in raw_fields
                if f not in COMMITTEE_VISIBLE_FIELDS
            ]
            # 个人信息表固定带三张照片，其中实地采集照片班委平时看不到
            if req.export_type == TYPE_PDF:
                candidates.append(("on_site_photo", "实地照片"))
        sensitive_fields = [
            ExportDetailField(prop=prop, label=label)
            for prop, label in candidates
        ]
    sensitive_notice = ""
    if sensitive_fields:
        sensitive_notice = (
            "申请人平时无权查看以下字段，导出文件生成后其将获得："
            + "、".join(field.label for field in sensitive_fields)
            + "。请确认是否有必要授权。"
        )
    # 签字图样：**不看申请人是谁**，一律提示。它比上面那些字段更麻烦 ——
    # 一张签字可以贴到任何纸上，流出去等于把「本人签过」这件事交出去了
    if req.export_type == TYPE_PHOTO and SIGN_PHOTO in raw_fields:
        sign_notice = "本次包含签字图样，属于极敏感信息，务必妥善保管和使用。"
        sensitive_notice = f"{sensitive_notice}{sign_notice}" if sensitive_notice else sign_notice

    return {
        "request": _to_response(req),
        "students": [
            ExportTargetStudent(student_no=s.student_no, name=s.name or s.student_no)
            for s in students
        ],
        "fields": fields,
        "field_summary": field_summary,
        "pdf_sections": pdf_sections,
        "sensitive_fields": sensitive_fields,
        "sensitive_notice": sensitive_notice,
        "total": len(students),
    }


@router.get("/{req_id}/download", summary="下载已通过的导出文件")
def download_file(
    req_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(committee_required),
):
    req = db.query(ExportRequest).filter(ExportRequest.id == req_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="申请不存在")

    # 申请人自己或管理员可以下载
    if req.student_no != user.student_no and user.role != "admin":
        raise HTTPException(status_code=403, detail="无权下载")

    if req.status not in ("generated", "approved"):
        raise HTTPException(status_code=400, detail=f"文件未生成或已被驳回（当前状态：{req.status}）")
    if _is_expired(req):
        raise HTTPException(
            status_code=410,
            detail="下载已过期：导出批准后 24 小时内有效，请重新提交申请",
        )

    if not req.file_name:
        raise HTTPException(status_code=400, detail="文件不存在")

    fpath = EXPORT_DIR / req.file_name
    if not fpath.exists():
        raise HTTPException(status_code=404, detail="文件已被清理")

    content = fpath.read_bytes()
    # 文件到手，这件对下载者就算办完了 —— 「已通过可下载」那条自动算已读
    # （只清下载者自己的，管理员代下不代表申请人看过）
    settle_topic(db, f"export:{req.id}", student_no=user.student_no)
    display_name = req.file_original_name or fpath.name

    # 下发行写进文件访问日志：导出文件带水印，溯源页要能回答「是谁下载走的」。
    # 只凭导出申请只知道「谁申请的、何时生成的」，申请人可以自己下、管理员也能代下，
    # 两件事分的不是同一个人。
    log_user_file_access(
        db, user,
        source="export",
        file_id=req.id,
        file_title=display_name,
        action="download",
        ip=get_client_ip(request),
    )
    db.commit()

    if req.export_type == TYPE_EXCEL:
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        mime = "application/zip"

    return Response(
        content=content,
        media_type=mime,
        headers={
            "Content-Disposition": f"attachment; filename*=utf-8''{quote(display_name, safe='')}",
            "Content-Length": str(len(content)),
        },
    )


@router.get(
    "/{req_id}/download/hash",
    response_model=FileHashResponse,
    summary="导出文件哈希（md5 / sha1 / sha256）",
)
def download_file_hash(
    req_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(committee_required),
):
    """权限、状态和过期口径同下载；只算哈希，不记下载日志、不清理已读"""
    req = db.query(ExportRequest).filter(ExportRequest.id == req_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="申请不存在")
    if req.student_no != user.student_no and user.role != "admin":
        raise HTTPException(status_code=403, detail="无权下载")
    if req.status not in ("generated", "approved"):
        raise HTTPException(status_code=400, detail=f"文件未生成或已被驳回（当前状态：{req.status}）")
    if _is_expired(req):
        raise HTTPException(
            status_code=410,
            detail="下载已过期：导出批准后 24 小时内有效，请重新提交申请",
        )
    if not req.file_name:
        raise HTTPException(status_code=400, detail="文件不存在")
    fpath = EXPORT_DIR / req.file_name
    if not fpath.exists():
        raise HTTPException(status_code=404, detail="文件已被清理")
    return file_hash_payload(fpath, req.file_original_name or fpath.name)


# ---------------------------------------------------------------------------
# 管理员侧：列表、审批
# ---------------------------------------------------------------------------

@router.get("", response_model=ExportRequestListResponse, summary="导出申请列表")
def list_requests(
    status: str = Query("", description="按状态筛选，空=全部"),
    keyword: str | None = Query(None, description="按提交人姓名或学号模糊搜索"),
    start: date | None = Query(None, description="提交日期起始，含当天"),
    end: date | None = Query(None, description="提交日期结束，含当天"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(committee_required),
):
    """班委能看全部申请列表（只读），管理员能审批。

    班委也能看别人的申请（姓名和类型），这样大家知道导出申请的进度，
    但只有自己的能下载（下载接口另外做权限控制）。
    """
    q = db.query(ExportRequest)
    if status:
        q = q.filter(ExportRequest.status == status)
    person_match = keyword_like(keyword, ExportRequest.student_name, ExportRequest.student_no)
    if person_match is not None:
        q = q.filter(person_match)
    q = created_between(q, ExportRequest.created_at, start, end)
    total = q.count()
    items = (
        q.order_by(desc(ExportRequest.created_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {"total": total, "items": [_to_response(r) for r in items]}


@router.post("/{req_id}/approve", response_model=ExportRequestResponse, summary="通过导出申请")
def approve_request(
    req_id: int,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(admin_required),
    ip: str = Depends(get_client_ip),
):
    req = db.query(ExportRequest).filter(ExportRequest.id == req_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="申请不存在")
    if req.status != "pending":
        raise HTTPException(status_code=400, detail=f"当前状态为 {req.status}，无法审批")

    req.status = "approved"
    req.reviewer_name = account_name(db, user)
    req.reviewer_no = user.student_no
    req.reviewed_at = datetime.now()
    db.flush()

    # 同步生成文件（班级体量小，秒级完成）
    _generate_and_save(req, db)

    # 操作日志：记一条，target_student_nos 写入全部学号
    scope_param = json.loads(req.scope_param) if req.scope_param else None
    students = resolve_students(db, req.scope_type, scope_param)
    log_target, target_nos = _log_target(students)
    log_operation(
        db, user,
        "通过导出申请",
        log_target,
        _log_detail(req.export_type, req.scope_type, len(students),
                    json.loads(req.fields) if req.fields else None,
                    _pdf_sections(req)),
        ip=ip,
        target_student_nos=target_nos,
    )

    # 日志和上面那批改动一起提交。别省这一步：log_operation 只 add 不 commit，
    # 请求结束时 session 直接关掉，日志会被回滚掉（通过/驳回两处的日志曾经就这么丢的）
    db.commit()

    # 通知申请人。批这一下就把待办了结了，先清再发（新消息得保持未读）
    settle_topic(db, f"export:{req.id}")
    notify(
        db,
        background,
        recipients(db, only_no=req.student_no),
        "导出申请已通过",
        f"你申请的{_display_name_for_type(req.export_type)}已通过审核，可前往学生信息页下载",
        level="timeSensitive",
        page="/my-info?tab=workspace&sub=submitted",
        topic=f"export:{req.id}",
    )

    db.refresh(req)
    return _to_response(req)


@router.post("/{req_id}/reject", response_model=ExportRequestResponse, summary="驳回导出申请")
def reject_request(
    req_id: int,
    body: ExportRejectRequest,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(admin_required),
    ip: str = Depends(get_client_ip),
):
    req = db.query(ExportRequest).filter(ExportRequest.id == req_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="申请不存在")
    if req.status != "pending":
        raise HTTPException(status_code=400, detail=f"当前状态为 {req.status}，无法审批")

    req.status = "rejected"
    req.reviewer_name = account_name(db, user)
    req.reviewer_no = user.student_no
    req.reject_reason = body.reason
    req.reviewed_at = datetime.now()

    # 操作日志：记一条，target_student_nos 写入全部学号
    scope_param = json.loads(req.scope_param) if req.scope_param else None
    students = resolve_students(db, req.scope_type, scope_param)
    log_target, target_nos = _log_target(students)
    log_operation(
        db, user,
        "驳回导出申请",
        log_target,
        _log_detail(req.export_type, req.scope_type, len(students),
                    json.loads(req.fields) if req.fields else None,
                    _pdf_sections(req))
        + f"，理由：{body.reason}",
        ip=ip,
        target_student_nos=target_nos,
    )
    # 状态改动和日志一起提交（log_operation 只 add 不 commit，见 approve 里的说明）
    db.commit()

    settle_topic(db, f"export:{req.id}")
    notify(
        db,
        background,
        recipients(db, only_no=req.student_no),
        "导出申请被驳回",
        f"你申请的{_display_name_for_type(req.export_type)}被驳回：{body.reason}",
        level="timeSensitive",
        page="/my-info?tab=workspace&sub=submitted",
        topic=f"export:{req.id}",
    )

    return _to_response(req)
