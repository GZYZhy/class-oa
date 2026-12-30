"""请假申请：学生提交，管理员审核（批准时可填班导师意见、选谁的签字），
通过后申请人本人和管理员都能下载生成好的 PDF 请假审批表（带不可见溯源水印）
"""

import json
import os
import shutil
import uuid
import zipfile
from io import BytesIO
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
    Query,
)
from fastapi.responses import FileResponse, Response
from sqlalchemy import desc
from sqlalchemy.orm import Session

from ..services.scan_original_service import save_original, original_info, original_response, remove_with_original
from ..config import BASE_DIR
from ..utils.attachments import MAX_ATTACHMENT_BYTES
from ..database import get_db
from ..models import LeaveRequest, Student, User
from ..schemas import (
    LeaveAdvisorSignature,
    LeaveCollegeSignature,
    LeaveCorrectRequest,
    LeaveRequestCreate,
    LeaveRequestResponse,
    LeaveRejectRequest,
    FileHashResponse,
)
from ..services import (
    TOKEN_SOURCE_LEAVE,
    TOKEN_SOURCE_LEAVE_PROOF,
    add_invisible_watermark,
    clip,
    display_name,
    log_operation,
    log_file_access,
    log_user_file_access,
    make_watermark_token,
    notify,
    recipients,
    settle_topic,
)
from ..services.list_filters import created_between, keyword_like
from ..services.review_flow import (
    ADMIN_TODO,
    CLOSED,
    STATUS_CORRECTING,
    STATUS_PENDING,
    STATUS_REVOKED,
    accept,
    correct,
    require_accepted,
    resubmit,
    unaccept,
)
from ..services.signer_service import copy_signature, signer_options
from ..services.student_photo_service import sign_photo_path
from ..services.material_check_service import (
    build_leave_form_pdf, delete_material_versions,
)
from ..utils.media_type import guess_media_type
from ..utils.pdf_download import watermarked_download_response
from ..utils.file_digest import ensure_stable_download, file_hash_payload
from .deps import (
    admin_required,
    committee_required,
    get_client_ip,
    get_current_student,
    get_current_user,
    is_admin,
)

router = APIRouter(prefix="/api/leaves", tags=["请假申请"])

# 请假相关文件（辅助证明、班导师签字图副本）存放目录。
# 吃环境变量是为了测试能指到临时目录去 —— 不吃的话接口测试一调「批准（带签字）」
# 就会往真实数据目录里写文件（照 PHOTO_DIR 的先例）
LEAVE_DIR = Path(os.environ.get("LEAVE_DIR") or BASE_DIR / "data" / "leaves")
LEAVE_DIR.mkdir(parents=True, exist_ok=True)

# 允许的辅助证明文件类型
ALLOWED_PROOF_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"}
# 单个文件大小上限 50MB
MAX_PROOF_SIZE = MAX_ATTACHMENT_BYTES

# 可选的请假类型
LEAVE_TYPES = ("病假", "事假", "公假")

# 请假审批只有管理员能做（见 approve_leave），所以「待审核」的推送也只发给管理员
APPROVER_ROLES = ["admin"]


def _safe_name(original: str) -> str:
    """提取后缀，生成安全的存储文件名"""
    ext = Path(original).suffix.lower() if original else ""
    if ext not in ALLOWED_PROOF_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"不支持的文件类型：{ext}，仅支持 PDF / 图片")
    return f"{uuid.uuid4().hex}{ext}"


def _check_fields(
    leave_type: str, start_at: datetime, end_at: datetime, reason: str,
) -> tuple[datetime, datetime]:
    """提交、修改与代理批共用的字段校验（几条路必须一模一样，所以抽出来一处写）

    顺带把起止时间截到整点再返回——**调用方必须拿返回值去落库**，别继续用传进来的
    那两个参数，否则就白截了。
    """
    # 请假只记到「小时」：表单只让选时，审批表模板也按「年 月 日 时」打印。
    # 前端虽然只送 HH:00，但接口是公开的，直接调 API 的人可能带着分钟进来，
    # 落库就会出现「08:37」这种表单上根本选不出来的时间。在入口统一截断，
    # 单人提交、本人修改、班委代提三条路走的是同一处，口径不可能不一致。
    start_at = start_at.replace(minute=0, second=0, microsecond=0)
    end_at = end_at.replace(minute=0, second=0, microsecond=0)
    if leave_type not in LEAVE_TYPES:
        raise HTTPException(status_code=400, detail=f"请假类型只能是：{'/'.join(LEAVE_TYPES)}")
    # 校验在截断之后做：最终落库的就是这一对整点
    if end_at <= start_at:
        raise HTTPException(status_code=400, detail="结束时间必须晚于开始时间")
    if not reason.strip():
        raise HTTPException(status_code=400, detail="请假事由不能为空")
    return start_at, end_at


async def _save_proof(proof: UploadFile, original: UploadFile | None = None) -> str:
    """校验并落盘一份证明材料，返回存盘文件名（提交与修改共用）"""
    if not proof.filename:
        raise HTTPException(status_code=400, detail="请上传请假辅助证明")
    proof_name = _safe_name(proof.filename)
    content = await proof.read()
    if len(content) > MAX_PROOF_SIZE:
        raise HTTPException(status_code=400, detail="证明文件大小不能超过 50MB")
    with open(LEAVE_DIR / proof_name, "wb") as f:
        f.write(content)
    try:
        await save_original(LEAVE_DIR, proof_name, original)
    except BaseException:
        remove_with_original(LEAVE_DIR, proof_name)
        raise
    return proof_name


def _to_response(leave: LeaveRequest) -> LeaveRequestResponse:
    resp = LeaveRequestResponse.model_validate(leave)
    info = original_info(LEAVE_DIR, leave.proof_file)
    resp.proof_raw_name = info["name"] if info else None
    # 派生字段：只要「签没签」。签字图副本的文件名不进响应 —— 前端拿不到它
    # 也就拼不出别的下载地址，需要看图时照旧走签字审批那条链
    resp.has_advisor_sign = bool(leave.advisor_sign_file)
    resp.has_college_sign = bool(leave.college_sign_file)
    return resp


def _save_advisor_signature(
    db: Session, leave: LeaveRequest, payload: LeaveAdvisorSignature | None,
) -> Path | None:
    """把班导师意见与签字写进这条请假记录（供批准与补签字共用）

    返回新落下的签字图副本路径（没签字就是 None），调用方在 commit 失败时拿它删副本 ——
    「先落签字再改状态」的代价就是这一步，不然会留下一个没人引用的孤儿文件。
    """
    payload = payload or LeaveAdvisorSignature()

    # 意见**空着就不动**：批准时留空本来就没意见（记录是新的），而补签字那条路上
    # 空意见是「这次不填」，不能把当初批的时候写的那段话顺手抹掉
    opinion = payload.advisor_opinion.strip()
    if opinion:
        leave.advisor_opinion = opinion

    sign_no = payload.advisor_sign_no.strip()
    if not sign_no:
        # 「暂不签字」：一个字都不动（补签字走这个函数时已经先卡过 400 了）
        return None

    # 副本落进 LEAVE_DIR，按单据 id 起名（见 services/signer_service.py）
    dest, signer_name = copy_signature(db, sign_no, LEAVE_DIR, f"sign_{leave.id}")
    leave.advisor_sign_no = sign_no
    leave.advisor_sign_name = signer_name
    leave.advisor_sign_file = dest.name
    return dest


def _save_college_signature(
    db: Session, leave: LeaveRequest,
    payload: LeaveAdvisorSignature | LeaveCollegeSignature | None,
) -> Path | None:
    """把学院意见与辅导员签字写进记录，规则和班导师那一套一致"""
    payload = payload or LeaveAdvisorSignature()
    opinion = payload.college_opinion.strip()
    if opinion:
        leave.college_opinion = opinion

    sign_no = payload.college_sign_no.strip()
    if not sign_no:
        return None
    dest, signer_name = copy_signature(db, sign_no, LEAVE_DIR, f"college_sign_{leave.id}")
    leave.college_sign_no = sign_no
    leave.college_sign_name = signer_name
    leave.college_sign_file = dest.name
    return dest


# ---------- 学生端 ----------

@router.get("/my", response_model=list[LeaveRequestResponse], summary="我的请假记录")
def my_leaves(
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    """当前登录学生自己的请假申请，按时间倒序"""
    rows = (
        db.query(LeaveRequest)
        .filter(LeaveRequest.student_id == student.id)
        .order_by(desc(LeaveRequest.id))
        .all()
    )
    return [_to_response(r) for r in rows]


@router.post("", response_model=LeaveRequestResponse, summary="提交请假申请")
async def submit_leave(
    # BackgroundTasks 必须放在最前：它没有默认值，排在下面那些带默认值的参数后面会语法报错
    background: BackgroundTasks,
    leave_type: str = Form(..., description="病假/事假/公假"),
    start_at: datetime = Form(..., description="开始时间，精确到小时"),
    end_at: datetime = Form(..., description="结束时间，精确到小时"),
    reason: str = Form(..., description="请假事由"),
    travel_mode: str = Form(""),
    travel_detail: str = Form(""),
    destination: str = Form(""),
    destination_phone: str = Form(""),
    proof: UploadFile | None = File(None, description="请假辅助证明（图片或 PDF，选填；可后由管理员补录）"),
    proof_original: UploadFile | None = File(None, description="扫描处理前的原图，仅管理员可下载"),
    user: User = Depends(get_current_user),
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    if proof_original is not None and (proof is None or not proof.filename):
        raise HTTPException(400, "原图必须与证明材料一同提交")
    start_at, end_at = _check_fields(leave_type, start_at, end_at, reason)
    # 证明选填：原则上应提交，但允许先交申请、后由管理员补录（包括批准之后）。
    # 浏览器没选文件时可能送来一个 filename 为空的空文件，和没传一样处理
    proof_name = None
    proof_original_name = None
    if proof is not None and proof.filename:
        proof_name = await _save_proof(proof, proof_original)
        proof_original_name = proof.filename

    leave = LeaveRequest(
        student_id=student.id,
        student_no=student.student_no,
        student_name=student.name,
        leave_type=leave_type,
        start_at=start_at,
        end_at=end_at,
        reason=reason.strip(),
        travel_mode=travel_mode.strip(),
        travel_detail=travel_detail.strip(),
        destination=destination.strip(),
        destination_phone=destination_phone.strip(),
        proof_file=proof_name,
        proof_original_name=proof_original_name,
        status="pending",
    )
    db.add(leave)
    log_operation(
        db, user, "提交请假申请",
        target=f"{student.student_no} {student.name}",
        detail=f"{leave_type}：{start_at:%Y-%m-%d %H时} ~ {end_at:%Y-%m-%d %H时}"
               + ("" if proof_name else "（未附证明，可后补）"),
        ip=ip,
    )
    db.commit()
    db.refresh(leave)

    # 提醒管理员来审。待办性质，用 timeSensitive 让它能穿透专注模式。
    # 跳转必须带 ?tab=leave：审批在「审核中心」页，默认停在信息修改那个 tab，
    # 不带参数的话管理员点进来看到的是「没有修改申请」
    #
    # **不排除提交人自己**：他自己就是审批人时（管理员给自己提请假），这件照样
    # 等着他审，排除掉就没人收到待办提醒了。详见 notify_service.recipients
    notify(
        db,
        background,
        recipients(db, roles=APPROVER_ROLES),
        "有新的请假申请待审核",
        f"{student.name} 提交了{leave_type}，等待你审核",
        level="timeSensitive",
        page="/review?tab=leave",
        topic=f"leave:{leave.id}",
    )
    return _to_response(leave)


@router.put("/{leave_id}", response_model=LeaveRequestResponse, summary="修改请假申请（未办结时）")
async def update_leave(
    leave_id: int,
    leave_type: str = Form(..., description="病假/事假/公假"),
    start_at: datetime = Form(..., description="开始时间，精确到小时"),
    end_at: datetime = Form(..., description="结束时间，精确到小时"),
    reason: str = Form(..., description="请假事由"),
    travel_mode: str = Form(""),
    travel_detail: str = Form(""),
    destination: str = Form(""),
    destination_phone: str = Form(""),
    # 不传就是「证明文件不动」；传了就把旧的换成新的（旧文件提交成功后删掉）
    proof: UploadFile | None = File(None),
    proof_original: UploadFile | None = File(None, description="扫描处理前的原图，与 proof 一起更换"),
    user: User = Depends(get_current_user),
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """申请人自己改：待受理、待补正这两种状态能改，其余一律 400

    字段是**整套覆盖**，跟重新提交一次一样 —— 少传一个就等于清空它，所以前端
    编辑时必须把原值都带上。

    改完的落点分两种（见 review_flow.resubmit）：原本待补正的回到「已受理」——
    待补正也算已受理，受理没被撤销，只是材料要补齐，补完不必让班委再看一遍；
    原本待受理的仍是待受理，它本来就还没人看过。补正后重交也走这里，不必另开接口。

    **不发通知**：这条申请从头到尾都在管理员的「待处理」列表里（open 档含这两档状态），
    不需要再喊一声。
    """
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave or leave.student_id != student.id:
        raise HTTPException(status_code=404, detail="请假记录不存在")
    if leave.batch_no:
        raise HTTPException(
            status_code=403,
            detail="这条是班委代你提交的，要改请联系代提的人或管理员",
        )
    if leave.status not in (STATUS_PENDING, STATUS_CORRECTING):
        raise HTTPException(
            status_code=400,
            detail="该申请已受理，需要修改请联系班委先撤回受理",
        )

    if proof_original is not None and (proof is None or not proof.filename):
        raise HTTPException(400, "原图必须与证明材料一同提交")
    start_at, end_at = _check_fields(leave_type, start_at, end_at, reason)

    old_proof = leave.proof_file
    if proof is not None:
        leave.proof_file = await _save_proof(proof, proof_original)
        leave.proof_original_name = proof.filename

    leave.leave_type = leave_type
    leave.start_at = start_at
    leave.end_at = end_at
    leave.reason = reason.strip()
    leave.travel_mode = travel_mode.strip()
    leave.travel_detail = travel_detail.strip()
    leave.destination = destination.strip()
    leave.destination_phone = destination_phone.strip()
    # 只有「补正后重交」才算办件推进：学生那条「需要补交材料」随之了结。
    # 单纯改一改还在待受理的单子不算 —— 那条待办提醒仍然有效，标掉等于把
    # 还没审的事从红点里抹了
    was_correcting = leave.status == STATUS_CORRECTING
    resubmit(leave)

    log_operation(
        db, user, "修改请假申请",
        target=f"{leave.student_no} {leave.student_name}",
        detail=f"{leave_type}：{start_at:%Y-%m-%d %H时} ~ {end_at:%Y-%m-%d %H时}",
        ip=ip,
    )
    db.commit()
    # 提交成功了再删旧证明：反过来的话 commit 一失败，学生手里就只剩一条指着
    # 不存在文件的记录（照 approve 里「先落签字再改状态」的次序）
    if proof is not None and old_proof and old_proof != leave.proof_file:
        remove_with_original(LEAVE_DIR, old_proof)
    db.refresh(leave)
    if was_correcting:
        settle_topic(db, f"leave:{leave.id}")
    return _to_response(leave)


@router.delete("/{leave_id}", summary="撤销请假申请（待受理时）")
def delete_leave(
    leave_id: int,
    user: User = Depends(get_current_user),
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """申请人自己撤：**只有「待受理」能撤**，直接删掉记录和盘上的证明材料

    已受理的不给撤（那是班委看过、正在走流程的单子，要撤得先让班委撤回受理）；
    待补正的不给撤（是让补材料，不是让放弃，真不想办了跟班委说一声）。
    撤销**不留档、不通知**：撤回一条自己刚交的东西，不需要惊动谁。
    """
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave or leave.student_id != student.id:
        raise HTTPException(status_code=404, detail="请假记录不存在")
    if leave.batch_no:
        raise HTTPException(
            status_code=403,
            detail="这条是班委代你提交的，不能自己撤销，请联系代提的人或管理员",
        )
    if leave.status != STATUS_PENDING:
        raise HTTPException(status_code=400, detail="该申请已进入受理流程，不能撤销")

    log_operation(
        db, user, "撤销请假申请",
        target=f"{leave.student_no} {leave.student_name}",
        detail=f"{leave.leave_type}：{leave.start_at:%Y-%m-%d %H时} ~ {leave.end_at:%Y-%m-%d %H时}",
        ip=ip,
    )
    proof = leave.proof_file
    delete_material_versions(db, "leave_form", leave.id)
    db.delete(leave)
    db.commit()
    if proof:
        remove_with_original(LEAVE_DIR, proof)
    # 单子撤了，管理员收件箱里那条待办也就作废了。记录已经删掉，
    # 但消息里的 topic 是字符串，照样能对上
    settle_topic(db, f"leave:{leave.id}")
    return {"ok": True}


@router.get("/{leave_id}/proof", summary="查看/下载我的请假证明")
def my_proof(
    leave_id: int,
    download: bool = Query(False, description="true=作为附件下载，false=浏览器内预览"),
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """学生只能看自己的证明文件

    证明材料是 PDF 时盖隐写水印（来源码 lep，file_id 指向 leave_requests.id）——
    和系统生成的请假表用 lea 分开，免得溯源时报成「请假审批表」。照片按原字节发。

    预览与下载分开记 action（view / download），靠 URL 上那个 download 参数区分。
    溯源核对时不筛 action，核到 view 也算「这份确实是本实例下发的」。
    """
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave or leave.student_id != student.id:
        raise HTTPException(status_code=404, detail="请假记录不存在")
    # 代理批的证明是代提人上传的一份、同批共用，不对本人开放（前端也不给按钮，
    # 这里拦住手敲 URL）。要看材料找代提的人或管理员
    if leave.batch_no:
        raise HTTPException(
            status_code=403, detail="这条是班委代提的，证明材料请向代提人或管理员索取",
        )
    if not leave.proof_file:
        raise HTTPException(status_code=404, detail="没有证明文件")
    file_path = LEAVE_DIR / leave.proof_file
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="证明文件不存在")
    # 证明材料是学生传上来的 PDF，一样要能溯源：是 PDF 就盖水印，
    # 照片/Word 照旧原样给（见 utils/pdf_download）
    log_file_access(
        db, source="leave_proof", file_id=leave.id,
        user_no=student.student_no, user_name=student.name or "",
        file_title=f"{leave.student_name or student.name or '学生'}的请假证明", ip=ip,
        action="download" if download else "view",
    )
    db.commit()
    return watermarked_download_response(
        file_path,
        # 显式给类型：猜不出来时 Starlette 兜底成 text/plain，
        # 存成 .txt 的证明材料是打不开的（见 utils/media_type.py）
        media_type=guess_media_type(leave.proof_original_name, leave.proof_file),
        filename=leave.proof_original_name or leave.proof_file,
        token=make_watermark_token(
            leave.id, student.student_no, source=TOKEN_SOURCE_LEAVE_PROOF,
        ),
        disposition="attachment" if download else "inline",
    )


@router.get(
    "/{leave_id}/proof/hash",
    response_model=FileHashResponse,
    summary="我的请假证明文件哈希（仅非水印文件）",
)
def my_proof_hash(
    leave_id: int,
    student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    """权限同下载；PDF 下载时会盖水印，不提供哈希"""
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave or leave.student_id != student.id:
        raise HTTPException(status_code=404, detail="请假记录不存在")
    if leave.batch_no:
        raise HTTPException(
            status_code=403, detail="这条是班委代提的，证明材料请向代提人或管理员索取",
        )
    if not leave.proof_file:
        raise HTTPException(status_code=404, detail="没有证明文件")
    file_path = LEAVE_DIR / leave.proof_file
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="证明文件不存在")
    display_name = leave.proof_original_name or leave.proof_file
    ensure_stable_download(display_name, leave.proof_file)
    return file_hash_payload(file_path, display_name)


# ---------- 管理员端 ----------

# ---------- 代理请假：班委一次替多名同学提 ----------
#
# 为什么不在原有单条接口上加个「多人」参数：批量有自己的规矩 —— 一批共用一份
# 时间段、事由和证明材料，审核页聚成一行，审批一起受理、一起通过或驳回，且
# **不支持退回补正**（补正是针对单个人的材料，一批里没法挑一个人出来补）。
# 这些规矩叠在单人流程上会把原来的分支搅乱，所以另起一组接口。

# 一次最多替多少人提：够覆盖一个班，又不至于一屏勾不完
MAX_PROXY_STUDENTS = 60


def _batch_rows(db: Session, batch_no: str) -> list[LeaveRequest]:
    return (
        db.query(LeaveRequest)
        .filter(LeaveRequest.batch_no == batch_no)
        .order_by(LeaveRequest.id)
        .all()
    )


def _require_batch(db: Session, batch_no: str) -> list[LeaveRequest]:
    rows = _batch_rows(db, batch_no)
    if not rows:
        raise HTTPException(status_code=404, detail="批次不存在")
    return rows


def _batch_member(row: LeaveRequest) -> dict:
    return {
        "id": row.id,
        "student_no": row.student_no,
        "student_name": row.student_name,
        "status": row.status,
        "has_proof": bool(row.proof_file),
    }


def _require_proxy_single(leave: LeaveRequest) -> None:
    """单条审批接口碰到代理批里的记录时，一律让人去批次上操作

    一批要一起受理、一起批。允许单条动手就会出现「同批三个人状态各不相同」，
    审核页那行汇总也不知道该显示哪个状态。
    """
    if leave.batch_no:
        raise HTTPException(
            status_code=400, detail="这是班委代提的一批请假，请在批次上一起处理",
        )


@router.post("/proxy-batch", summary="代理请假（班委及以上，一次替多名同学）")
async def submit_proxy_batch(
    background: BackgroundTasks,
    student_nos: str = Form(..., description="学号 JSON 数组"),
    leave_type: str = Form(..., description="病假/事假/公假"),
    start_at: datetime = Form(..., description="开始时间，精确到小时"),
    end_at: datetime = Form(..., description="结束时间，精确到小时"),
    reason: str = Form(..., description="请假事由（一批共用）"),
    travel_mode: str = Form(""),
    travel_detail: str = Form(""),
    destination: str = Form(""),
    destination_phone: str = Form(""),
    proof: UploadFile | None = File(
        None, description="辅助证明（图片或 PDF，选填；一批共用一份，可后由管理员补录）",
    ),
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """班委替多名同学一次性提请假：同一套时间、事由与证明材料

    证明材料**选填、一批共用一份**（可后补）。被代理人不能自己改或撤（这是别人
    代提的），审核也只在批次上做。批准之后每个人照常收到通知、办件中心里各有自己
    的一条、也能各自下载自己的审批表；代提的班委和管理员可以把整批打成 zip。
    """
    # 截到整点：一批人共用同一对起止时间，和单人提交同一套口径
    start_at, end_at = _check_fields(leave_type, start_at, end_at, reason)

    try:
        raw_nos = json.loads(student_nos)
    except (json.JSONDecodeError, TypeError):
        raise HTTPException(status_code=400, detail="学号列表格式不对")
    if not isinstance(raw_nos, list):
        raise HTTPException(status_code=400, detail="学号列表格式不对")

    # 去重但保留顺序：同一个人被勾两次不该出现两条一样的请假
    nos: list[str] = []
    for item in raw_nos:
        no = str(item or "").strip()
        if no and no not in nos:
            nos.append(no)
    if not nos:
        raise HTTPException(status_code=400, detail="请至少选择一名同学")
    if len(nos) > MAX_PROXY_STUDENTS:
        raise HTTPException(
            status_code=400, detail=f"一次最多替 {MAX_PROXY_STUDENTS} 名同学请假",
        )

    students = {
        row.student_no: row
        for row in db.query(Student).filter(Student.student_no.in_(nos)).all()
    }
    missing = [no for no in nos if no not in students]
    if missing:
        raise HTTPException(
            status_code=400, detail=f"这些学号查不到：{'、'.join(missing[:5])}",
        )

    # 证明材料一批只落盘一份，所有成员指向同一个文件名。
    # 共享而不是每人复制：一份材料几十上百 KB，二十人就是几 MB 的重复，
    # 而且材料改了要改二十处。生命周期跟着批次走（批里不能单独删）。
    proof_name = None
    proof_original_name = None
    if proof is not None and proof.filename:
        proof_name = await _save_proof(proof)
        proof_original_name = proof.filename

    batch_no = uuid.uuid4().hex[:12]
    proxy_name = display_name(db, user)
    created: list[LeaveRequest] = []
    for no in nos:
        student = students[no]
        leave = LeaveRequest(
            student_id=student.id,
            student_no=student.student_no,
            student_name=student.name,
            leave_type=leave_type,
            start_at=start_at,
            end_at=end_at,
            reason=reason.strip(),
            travel_mode=travel_mode.strip(),
            travel_detail=travel_detail.strip(),
            destination=destination.strip(),
            destination_phone=destination_phone.strip(),
            proof_file=proof_name,
            proof_original_name=proof_original_name,
            status="pending",
            batch_no=batch_no,
            proxy_by_no=user.student_no,
            proxy_by_name=proxy_name,
        )
        db.add(leave)
        created.append(leave)

    log_operation(
        db, user, "代理请假",
        target=f"{len(created)} 名同学",
        detail=(
            f"批号 {batch_no}；{leave_type}：{start_at:%Y-%m-%d %H时} ~ "
            f"{end_at:%Y-%m-%d %H时}"
            + ("" if proof_name else "（未附证明，可后补）")
        ),
        ip=ip,
    )
    db.commit()
    for leave in created:
        db.refresh(leave)

    # 审批人：一条汇总，别一次刷 N 条待办
    notify(
        db, background, recipients(db, roles=APPROVER_ROLES),
        "有新的代理请假待审核",
        f"{proxy_name} 替 {len(created)} 名同学提交了{leave_type}，等待你审核",
        level="timeSensitive", page="/review?tab=leave",
        topic=f"leave:{created[0].id}",
    )
    # 被代理人：逐个告诉 —— 「有人替我请了假」是影响本人权益的事，必须知情
    for leave in created:
        notify(
            db, background, recipients(db, only_no=leave.student_no),
            "班委替你提交了请假申请",
            f"{proxy_name} 代你提交了{leave_type}（{start_at:%m-%d %H时} 起），等待审核",
            level="timeSensitive", page="/leave?tab=record",
            topic=f"leave:{leave.id}",
        )

    return {
        "batch_no": batch_no,
        "count": len(created),
        "items": [_to_response(row) for row in created],
    }


def _rows_of_matched_batches(db: Session, base, keyword) -> list[LeaveRequest]:
    """关键词命中的行 + 它们所在整批的全部行，按 id 倒序

    *base* 是**已经按状态和日期筛过**的查询。审核页要的是「一批一行」，
    所以关键词虽然只命中某几个人，也要把整批取回来 —— 否则「搜代提交人」的
    结果是一批被削掉一半，count 和成员名单都不对。

    整批的行仍然从 *base* 里取，所以状态与日期这两个过滤条件照旧生效：
    不能因为「凑齐整批」就把不符合的行偷偷塞回来。代提的批通常同状态、同时刻，
    实际不会有差别，但不能靠这个假设。
    """
    kw = (keyword or "").strip()
    if not kw:
        return base.order_by(desc(LeaveRequest.id)).all()

    # 批号、代提交人、被代理的学生 —— 这三类都该能搜到
    hit = keyword_like(
        kw,
        LeaveRequest.batch_no,
        LeaveRequest.proxy_by_no,
        LeaveRequest.proxy_by_name,
        LeaveRequest.student_no,
        LeaveRequest.student_name,
    )
    matched = base.filter(hit).all()
    if not matched:
        return []

    # 命中的行里，带批号的把整批拉回来；不带批号的就是单人申请，它自己算一整条
    batch_nos = {row.batch_no for row in matched if row.batch_no}
    single_ids = {row.id for row in matched if not row.batch_no}

    rows = []
    if batch_nos:
        rows.extend(base.filter(LeaveRequest.batch_no.in_(batch_nos)).all())
    if single_ids:
        rows.extend(base.filter(LeaveRequest.id.in_(single_ids)).all())
    rows.sort(key=lambda row: row.id, reverse=True)
    return rows


@router.get("/batches", summary="请假批次（审核页用，一批一行）")
def list_leave_batches(
    status: str | None = Query(
        None,
        description="与单人列表同口径：pending/accepted/correcting/approved/rejected/revoked，"
                    "open = 待处理，closed = 已办结",
    ),
    keyword: str | None = Query(
        None, description="按批号、代提交人（姓名/学号）或被代理学生的姓名/学号搜索",
    ),
    start: date | None = Query(None),
    end: date | None = Query(None),
    _: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """审核页用的聚合视图：**一批一行**，单人申请也各占一行（count=1）

    为什么不在 /leaves 上加个 group 参数：那个接口被「我的请假」「工作台」等好几处
    在用，改它的返回形状会牵连一片；审核页要的是另一种形状，单独给一条路更省事。

    **关键词命中就返回整批**：搜批号、搜代提交人的姓名/学号，要看的是「那一批」，
    而不是把一批里的某几个人挑出来。所以先按关键词找出命中的行，再把这些行所在的
    整批全部取回（见 _rows_of_matched_batches），而不是直接拿过滤后的行去分组 ——
    后者会让 10 人的代提批只剩匹配上的两三个人，count 也跟着变小。
    """
    query = db.query(LeaveRequest)
    if status == "open":
        query = query.filter(LeaveRequest.status.in_(ADMIN_TODO))
    elif status == "closed":
        query = query.filter(LeaveRequest.status.in_(CLOSED))
    elif status:
        query = query.filter(LeaveRequest.status == status)
    query = created_between(query, LeaveRequest.created_at, start, end)

    rows = _rows_of_matched_batches(db, query, keyword)

    # 按批号归组：空批号的每条自成一组（单人申请）
    groups: dict[str, list[LeaveRequest]] = {}
    for row in rows:
        key = row.batch_no or f"s:{row.id}"
        groups.setdefault(key, []).append(row)

    items = []
    for key, members in groups.items():
        first = members[0]
        items.append({
            "key": key,
            "batch_no": first.batch_no or "",
            "count": len(members),
            "status": first.status,
            "leave_type": first.leave_type,
            "start_at": first.start_at,
            "end_at": first.end_at,
            "reason": first.reason,
            "created_at": first.created_at,
            "proxy_by_no": first.proxy_by_no or "",
            "proxy_by_name": first.proxy_by_name or "",
            "has_proof": bool(first.proof_file),
            "proof_original_name": first.proof_original_name or "",
            # 签字信息同批一致（整批批准时一起快照），取第一条即可
            "has_advisor_sign": bool(first.advisor_sign_file),
            "advisor_sign_name": first.advisor_sign_name or "",
            "has_college_sign": bool(first.college_sign_file),
            "college_sign_name": first.college_sign_name or "",
            "reject_reason": first.reject_reason or "",
            "ids": [row.id for row in members],
            "members": [_batch_member(row) for row in members],
        })
    items.sort(key=lambda item: max(item["ids"]), reverse=True)
    return {"items": items}


@router.post("/batches/{batch_no}/accept", summary="受理整批代理请假（管理员）")
def accept_batch(
    batch_no: str,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    rows = _require_batch(db, batch_no)
    changed = 0
    for leave in rows:
        if accept(leave):
            changed += 1
    if changed:
        log_operation(
            db, user, "受理代理请假",
            target=f"{len(rows)} 名同学",
            detail=f"批号 {batch_no}，其中 {changed} 条新受理",
            ip=ip,
        )
        db.commit()
    return {"message": f"已受理 {len(rows)} 条", "count": len(rows)}


@router.post("/batches/{batch_no}/approve", summary="通过整批代理请假（管理员）")
def approve_batch(
    batch_no: str,
    background: BackgroundTasks,
    payload: LeaveAdvisorSignature | None = None,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """一批一起通过：班导师意见与签字（选填）对这一批每个人都生效

    状态不齐就整批不批 —— 只批一半会让审核页那一行不知道该显什么。
    """
    rows = _require_batch(db, batch_no)
    wrong = [row for row in rows if row.status != "accepted"]
    if wrong:
        raise HTTPException(
            status_code=400, detail="这批里还有没受理的（或已经办结的），请先整批受理",
        )

    snapshots: list[Path] = []
    notified: list[tuple[int, str, str]] = []
    try:
        for leave in rows:
            snapshot = _save_advisor_signature(db, leave, payload)
            if snapshot:
                snapshots.append(snapshot)
            snapshot = _save_college_signature(db, leave, payload)
            if snapshot:
                snapshots.append(snapshot)
            leave.status = "approved"
            leave.reviewed_at = datetime.now()
            leave.reviewer_no = user.student_no
            leave.reviewer_name = display_name(db, user)
            notified.append((leave.id, leave.student_no, leave.leave_type))
        log_operation(
            db, user, "通过代理请假（整批）",
            target=f"{len(rows)} 名同学",
            detail=(
                f"批号 {batch_no}；班导师签字：{rows[0].advisor_sign_name or '暂不签字'}"
                f"；辅导员签字：{rows[0].college_sign_name or '暂不签字'}"
            ),
            ip=ip,
        )
        db.commit()
    except Exception:
        db.rollback()
        for path in snapshots:
            path.unlink(missing_ok=True)
        raise

    # 逐个通知：每个人办件中心里是各自的一条，通知也该是各自的一条
    for leave_id, student_no, leave_type in notified:
        settle_topic(db, f"leave:{leave_id}")
        notify(
            db, background, recipients(db, only_no=student_no),
            "请假申请已通过",
            f"你的{leave_type}已通过审核（由班委代提）",
            level="timeSensitive", page="/leave?tab=record",
            topic=f"leave:{leave_id}",
        )
    return {"message": f"已通过 {len(rows)} 条", "count": len(rows)}


@router.post("/batches/{batch_no}/reject", summary="驳回整批代理请假（管理员）")
def reject_batch(
    batch_no: str,
    payload: LeaveRejectRequest,
    background: BackgroundTasks,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """一批一起驳回：理由对每个人都一样

    代理请假**不支持退回补正**：补正是针对某一个人的材料，一批里挑不出谁该补。
    """
    rows = _require_batch(db, batch_no)
    wrong = [row for row in rows if row.status != "accepted"]
    if wrong:
        raise HTTPException(
            status_code=400, detail="这批里还有没受理的（或已经办结的），请先整批受理",
        )

    reason = payload.reason.strip()
    for leave in rows:
        leave.status = "rejected"
        leave.reject_reason = reason
        leave.reviewed_at = datetime.now()
        leave.reviewer_no = user.student_no
        leave.reviewer_name = display_name(db, user)
    log_operation(
        db, user, "驳回代理请假（整批）",
        target=f"{len(rows)} 名同学",
        detail=f"批号 {batch_no}；理由：{reason}",
        ip=ip,
    )
    db.commit()

    for leave in rows:
        settle_topic(db, f"leave:{leave.id}")
        notify(
            db, background, recipients(db, only_no=leave.student_no),
            "请假申请被驳回",
            f"理由：{clip(reason)}",
            level="timeSensitive", page="/leave?tab=record",
            topic=f"leave:{leave.id}",
        )
    return {"message": f"已驳回 {len(rows)} 条", "count": len(rows)}


@router.get("/batches/{batch_no}/pdf/zip", summary="打包下载整批请假审批表（班委或管理员）")
def download_batch_zip(
    batch_no: str,
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """把整批已经通过的审批表打成一个 zip

    包里的每一份都是**下载人**的水印 —— 谁把包拿出去，水印就指向谁。
    只要有一份没通过就整批不给：混着未通过的批次打出来没有意义。
    """
    rows = _require_batch(db, batch_no)
    for row in rows:
        if row.status == STATUS_REVOKED:
            raise HTTPException(status_code=400, detail="这批里有已撤销的申请，不再提供审批表")
        if row.status != "approved":
            raise HTTPException(status_code=400, detail="整批通过之后才能打包下载")

    # 整批只记**一条**：28 份挨着记 28 行，访问日志页就没法看了。包里的令牌各带
    # 各的 leave.id，按 id 精确核对必然落空，溯源时靠「整批」这个标题前缀兜回这条
    # （见 admin 的 _match_file_access_log）。日志先 add、打包成功才 commit ——
    # 中途失败等于没发出去，不该留下一条「下载了」的记录
    log_user_file_access(
        db, user, source="leave_table", file_id=rows[0].id,
        file_title=f"请假审批表（整批 {len(rows)} 人：{rows[0].student_name} 等）",
        ip=ip,
    )

    buf = BytesIO()
    used: set[str] = set()
    packed = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as bundle:
        for row in rows:
            pdf_bytes = _build_leave_pdf(db, row, user.student_no)
            arcname = f"{row.student_name}_请假审批表_{row.start_at:%Y%m%d}.pdf"
            if arcname in used:
                stem = arcname[: -len(".pdf")]
                index = 2
                while f"{stem}({index}).pdf" in used:
                    index += 1
                arcname = f"{stem}({index}).pdf"
            used.add(arcname)
            bundle.writestr(arcname, pdf_bytes)
            packed += 1

    db.commit()
    filename = f"请假审批表_{rows[0].created_at:%Y%m%d}_{packed}人.zip"
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": "attachment; filename*=utf-8''" + quote(filename),
            "Cache-Control": "no-store",
        },
    )


@router.get("", response_model=list[LeaveRequestResponse], summary="请假申请列表（班委及以上可见）")
def list_leaves(
    status: str | None = Query(
        None,
        description="pending/accepted/correcting/approved/rejected/revoked；"
                    "open = 待处理（待受理+已受理），closed = 已办结（已通过+已驳回+已撤销），"
                    "不传为全部",
    ),
    keyword: str | None = Query(None, description="按提交人姓名或学号模糊搜索"),
    start: date | None = Query(None, description="提交日期起始，含当天"),
    end: date | None = Query(None, description="提交日期结束，含当天"),
    _: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """班委可以看列表和详情，但只有管理员能审批（通过/驳回）和生成 Word

    `open` 是「待处理」那一档：受理后状态会从 pending 变成 accepted，只看 pending
    的话「受理」这个动作看起来像把申请弄丢了，而菜单红点还照数它 —— 所以待办口径
    必须是「还没办结且轮到我动手的」，见 services/review_flow.py 的 ADMIN_TODO。
    默认档是「全部」：进来先看见所有的，要收窄再自己点
    """
    query = db.query(LeaveRequest)
    if status == "open":
        query = query.filter(LeaveRequest.status.in_(ADMIN_TODO))
    elif status == "closed":
        # 「已办结」= 三个终态。筛选器上就四档：待处理 / 待补正 / 已办结 / 全部 ——
        # 待受理与已受理合在「待处理」里（都要同一个人动手），已通过、已驳回和已撤销
        # 合在「已办结」里（谁都不用再动手），具体是哪个状态看行上的 tag
        query = query.filter(LeaveRequest.status.in_(CLOSED))
    elif status:
        query = query.filter(LeaveRequest.status == status)

    person_match = keyword_like(keyword, LeaveRequest.student_name, LeaveRequest.student_no)
    if person_match is not None:
        query = query.filter(person_match)
    query = created_between(query, LeaveRequest.created_at, start, end)

    rows = query.order_by(desc(LeaveRequest.id)).all()
    return [_to_response(r) for r in rows]


def _build_leave_pdf(db: Session, leave: LeaveRequest, downloader_no: str) -> bytes:
    """生成一份请假审批表（含不可见水印），单人下载与批量打包共用

    两处签字图：申请人自己的（两处都印）与班导师的（行 9）。缺图不报错，
    表照常出 —— 少一个签字不该让申请人拿不到表。
    """
    student = db.query(Student).filter(Student.id == leave.student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="学生信息不存在")
    advisor_sign = LEAVE_DIR / leave.advisor_sign_file if leave.advisor_sign_file else None
    college_sign = LEAVE_DIR / leave.college_sign_file if leave.college_sign_file else None
    pdf_bytes = build_leave_form_pdf(
        student, leave, db=db,
        applicant_sign=sign_photo_path(student),
        advisor_sign=advisor_sign,
        college_sign=college_sign,
    )
    # 不可见溯源水印。访问日志由调用方写（单份一条、整批打包一条），
    # 不在这里写：一批 28 份会变成 28 条重复日志，见 download_pdf / download_batch_zip。
    # 打水印失败不阻断 —— 申请人等着要表
    try:
        token = make_watermark_token(leave.id, downloader_no, source=TOKEN_SOURCE_LEAVE)
        pdf_bytes = add_invisible_watermark(pdf_bytes, token)
    except Exception as exc:  # noqa: BLE001 —— 故意兜住所有异常，就是要不阻断
        print(f"[请假表] 下水印失败（不影响下载）：{exc}", flush=True)
    return pdf_bytes


@router.get("/{leave_id}/pdf", summary="下载请假审批表 PDF（申请人本人或管理员）")
def download_pdf(
    leave_id: int,
    download: bool = Query(False, description="true=作为附件下载，false=浏览器内预览"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """只有审核通过的申请才能生成表；申请人本人和管理员下到的是**同一份**文件

    学生端那个「下载请假表」按钮就在走这条接口 —— 以前它是 admin_required，
    学生点下去必定 403，是个死按钮（见 LeaveApply.vue）。

    表里的水印用来溯源「谁下载的」，需要下载人是谁，所以不再用 admin_required 那种
    只认角色的依赖，改成拿当前账号自己比对。
    """
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave:
        raise HTTPException(status_code=404, detail="请假记录不存在")
    # 先判权限再判状态：不是自己的单子、内容什么样都不该让他知道
    if leave.student_no != user.student_no and not is_admin(user):
        raise HTTPException(status_code=403, detail="无权下载该请假表")
    if leave.status == STATUS_REVOKED:
        raise HTTPException(status_code=400, detail="该申请已撤销，不再提供请假审批表")
    if leave.status != "approved":
        raise HTTPException(status_code=400, detail="仅审核通过的申请可生成请假表")

    # 审批表也记一条下发行。以前「系统生成的表不记日志」，结果访问日志里只剩下
    # 学生传的证明材料，本人下自己的表和班委下别人的表都不留痕。先 add 再生成，
    # 水印时间戳必定晚于这一行（溯源按 ±5 秒核对，见 admin 的 _match_file_access_log）
    log_user_file_access(
        db, user, source="leave_table", file_id=leave.id,
        file_title=f"{leave.student_name}的请假审批表", ip=ip,
        action="download" if download else "view",
    )
    pdf_bytes = _build_leave_pdf(db, leave, user.student_no)
    db.commit()

    filename = f"{leave.student_name}_请假审批表_{leave.start_at:%Y%m%d}.pdf"
    # 申请人把表下走了，这件对他就算办完了 —— 「已通过」那条自动算已读。
    # 只清下载者自己的（管理员代下不代表学生看过），所以传 student_no
    settle_topic(db, f"leave:{leave.id}", student_no=user.student_no)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            # HTTP 头只能装 latin-1，中文文件名必须按 RFC 5987 百分号编码，
            # 否则 Starlette 在编码响应头时直接抛 UnicodeEncodeError（已踩过）
            "Content-Disposition": (
                ("attachment" if download else "inline")
                + "; filename*=utf-8''" + quote(filename)
            ),
            "Cache-Control": "no-store",
        },
    )


@router.post(
    "/{leave_id}/proof",
    response_model=LeaveRequestResponse,
    summary="补录请假证明（仅管理员）",
)
async def upload_proof(
    leave_id: int,
    proof: UploadFile = File(..., description="请假辅助证明（图片或 PDF）"),
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """给一条已有请假补上证明材料（已驳回的除外）。

    证明提交时是选填项；补录只换文件，不改变审核状态，也不发通知。
    旧文件在新文件提交成功后才删，失败时档案仍指向原来那份。
    """
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave:
        raise HTTPException(status_code=404, detail="请假记录不存在")
    # 驳回是「这件事不批了」的终态：再补材料也不会重新审，补了只会让人以为还有转机。
    # 已批准、已撤销、待受理、已受理都还能补（批准后补是为了留档）
    if leave.status == "rejected":
        raise HTTPException(status_code=400, detail="已驳回的申请不能再补证明")

    old_proof = leave.proof_file
    new_proof = await _save_proof(proof)
    # 代理批共用一份证明材料：补录也要整批生效，否则同批的人手里会是两份不同的纸。
    # 旧文件在所有成员都换成新的之后才删 —— 只换一条而删旧文件，同批其他人就指向了空
    targets = _batch_rows(db, leave.batch_no) if leave.batch_no else [leave]
    for row in targets:
        row.proof_file = new_proof
        row.proof_original_name = proof.filename
    log_operation(
        db, user, "补录请假证明",
        target=(
            f"{len(targets)} 名同学（批号 {leave.batch_no}）"
            if leave.batch_no
            else f"{leave.student_no} {leave.student_name}"
        ),
        detail="替换了原有证明" if old_proof else "补充了证明",
        ip=ip,
    )
    try:
        db.commit()
    except Exception:
        db.rollback()
        remove_with_original(LEAVE_DIR, new_proof)
        raise
    if old_proof and old_proof != new_proof:
        remove_with_original(LEAVE_DIR, old_proof)
    db.refresh(leave)
    return _to_response(leave)


@router.get("/{leave_id}/proof/admin", summary="下载请假证明文件（班委及以上）")
def admin_proof(
    leave_id: int,
    download: bool = Query(False, description="true=作为附件下载，false=浏览器内预览"),
    original: bool = Query(False, description="下载处理前原图，仅管理员可用"),
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """班委/管理员看证明文件

    是 PDF 就盖隐写水印（来源码 lep，file_id 指向 leave_requests.id），
    令牌记的是下这份文件的人。照片按原字节发。预览/下载靠 download 参数分开记。
    """
    if original and user.role != "admin":
        raise HTTPException(403, "只有管理员可下载原图")
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave:
        raise HTTPException(status_code=404, detail="请假记录不存在")
    if original:
        response = original_response(LEAVE_DIR, leave.proof_file)
        log_user_file_access(db, user, source="leave_proof", file_id=leave.id, file_title="处理前原图", action="download", ip=ip)
        db.commit()
        return response
    if not leave.proof_file:
        raise HTTPException(status_code=404, detail="没有证明文件")
    file_path = LEAVE_DIR / leave.proof_file
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="证明文件不存在")
    # 和申请人下到的是同一份文件，谁取走的靠水印认（班委、管理员都可能是取件人）
    log_user_file_access(
        db, user, source="leave_proof", file_id=leave.id,
        file_title=f"{leave.student_name or '学生'}的请假证明", ip=ip,
        action="download" if download else "view",
    )
    db.commit()
    return watermarked_download_response(
        file_path,
        # 显式给类型：猜不出来时 Starlette 兜底成 text/plain，
        # 存成 .txt 的证明材料是打不开的（见 utils/media_type.py）
        media_type=guess_media_type(leave.proof_original_name, leave.proof_file),
        filename=leave.proof_original_name or leave.proof_file,
        token=make_watermark_token(
            leave.id, user.student_no, source=TOKEN_SOURCE_LEAVE_PROOF,
        ),
        disposition="attachment" if download else "inline",
    )


@router.get(
    "/{leave_id}/proof/admin/hash",
    response_model=FileHashResponse,
    summary="请假证明文件哈希（班委及以上，仅非水印文件）",
)
def admin_proof_hash(
    leave_id: int,
    _: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """权限同 admin_proof；PDF 下载时会盖水印，不提供哈希"""
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave:
        raise HTTPException(status_code=404, detail="请假记录不存在")
    if not leave.proof_file:
        raise HTTPException(status_code=404, detail="没有证明文件")
    file_path = LEAVE_DIR / leave.proof_file
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="证明文件不存在")
    display_name = leave.proof_original_name or leave.proof_file
    ensure_stable_download(display_name, leave.proof_file)
    return file_hash_payload(file_path, display_name)


@router.post("/{leave_id}/accept", response_model=LeaveRequestResponse, summary="受理请假申请")
def accept_leave(
    leave_id: int,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """受理：这份材料看过了，可以进入审批

    前端在管理员打开证明材料时顺手发一个，另有一个「受理」按钮兜底（材料文件丢了、
    或者根本没附件的单子，只看是受理不了的）。已经受理过的原样返回（幂等）——
    反复打开材料不该报错。

    **不发通知**（用户口径）：受理只是审批人自己的一步，学生那边只看到状态变了；
    受理也不碰 reviewer_no / reviewed_at —— 那是审批结果的一部分，记上去会让这条
    申请提前出现在「我审批的」里。
    """
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave:
        raise HTTPException(status_code=404, detail="请假记录不存在")
    _require_proxy_single(leave)
    if accept(leave):
        log_operation(
            db, user, "受理请假申请",
            target=f"{leave.student_no} {leave.student_name}",
            detail=leave.leave_type,
            ip=ip,
        )
        db.commit()
        db.refresh(leave)
    return _to_response(leave)


@router.post("/{leave_id}/unaccept", response_model=LeaveRequestResponse, summary="撤回受理")
def unaccept_leave(
    leave_id: int,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """受理点错了的回头路：已受理 → 待受理

    只退受理，不动审批结果 —— 但已办结（通过/驳回）的单子本来就退不回来：审批一旦
    发出（通知已推送、PDF 已生成、签字图已快照），静默改写等于篡改已发出的正式单据
    （与「补签字不重审」同一条口径）。
    """
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave:
        raise HTTPException(status_code=404, detail="请假记录不存在")
    _require_proxy_single(leave)
    if not unaccept(leave):
        raise HTTPException(status_code=400, detail="该申请不在「已受理」状态，撤回不了")
    log_operation(
        db, user, "撤回受理请假申请",
        target=f"{leave.student_no} {leave.student_name}",
        detail=leave.leave_type,
        ip=ip,
    )
    db.commit()
    db.refresh(leave)
    return _to_response(leave)


@router.post("/{leave_id}/correcting", response_model=LeaveRequestResponse, summary="退回补正")
def correcting_leave(
    leave_id: int,
    payload: LeaveCorrectRequest,
    background: BackgroundTasks,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """材料不对，打回让申请人补齐（带理由，申请人看得见）

    和驳回分开：驳回是「这件事不批了」，补正是「补齐了还能批」。学生改完重交会回到
    「已受理」—— 受理没被撤销，不必让班委再看一遍。

    退回补正**要发通知**：这是一句需要学生动手的交代，不喊一声他不会知道材料被退回来了。
    """
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave:
        raise HTTPException(status_code=404, detail="请假记录不存在")
    if leave.batch_no:
        raise HTTPException(
            status_code=400,
            detail="代理请假不支持退回补正，请整批通过或驳回",
        )
    if not correct(leave, payload.reason):
        raise HTTPException(status_code=400, detail="只有已受理的申请才能退回补正")
    log_operation(
        db, user, "退回补正请假申请",
        target=f"{leave.student_no} {leave.student_name}",
        detail=f"理由：{payload.reason.strip()}",
        ip=ip,
    )
    targets = recipients(db, only_no=leave.student_no)
    db.commit()
    db.refresh(leave)

    # 退补正这一下就把管理员的待办了结了，先清再发：新消息（需要补交材料）得保持未读
    settle_topic(db, f"leave:{leave.id}")
    notify(
        db, background, targets, "请假申请需要补交材料",
        f"理由：{clip(leave.correction_reason)}", level="timeSensitive",
        page="/leave?tab=record",
        topic=f"leave:{leave.id}",
    )
    return _to_response(leave)


@router.get("/advisor-signers", summary="能当班导师签字人的账号（管理员）")
def advisor_signers(
    _: User = Depends(admin_required),
    db: Session = Depends(get_db),
):
    """列管理员、且签字图在盘上的账号，供批准时选「用谁的签字」

    口径与电动车那份（GET /api/ev-passes/signers）共用，见 services/signer_service.py
    """
    return signer_options(db)


@router.post("/{leave_id}/approve", response_model=LeaveRequestResponse, summary="通过请假申请")
def approve_leave(
    leave_id: int,
    background: BackgroundTasks,
    payload: LeaveAdvisorSignature | None = None,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """批准时可顺带填班导师意见、选一个管理员的签字（两者都选填）

    body 整个是可选的：老前端那句 `approveLeave(id)` 不带 body 也得照样能用。
    """
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave:
        raise HTTPException(status_code=404, detail="请假记录不存在")
    # 得先受理过；已办结的也不能再批一次（在已批准的单子上再点「通过」会重新快照
    # 签字、覆盖掉当初那张，外加把已发出的通知再来一遍）。两条都在这一句里
    _require_proxy_single(leave)
    require_accepted(leave)

    # 先把两份签字副本落盘再改状态：复制失败时这条还是 accepted，管理员能重试。
    # 任何一个快照失败或最终提交失败，都要把已落盘的副本删掉，别留孤儿文件。
    snapshots: list[Path] = []
    try:
        snapshot = _save_advisor_signature(db, leave, payload)
        if snapshot:
            snapshots.append(snapshot)
        snapshot = _save_college_signature(db, leave, payload)
        if snapshot:
            snapshots.append(snapshot)
        leave.status = "approved"
        leave.reviewed_at = datetime.now()
        leave.reviewer_no = user.student_no
        leave.reviewer_name = display_name(db, user)
        log_operation(
            db, user, "通过请假申请",
            target=f"{leave.student_no} {leave.student_name}",
            detail=(
                f"{leave.leave_type}：{leave.start_at:%Y-%m-%d %H时} ~ {leave.end_at:%Y-%m-%d %H时}"
                f"；班导师签字：{leave.advisor_sign_name or '暂不签字'}"
                f"；辅导员签字：{leave.college_sign_name or '暂不签字'}"
            ),
            ip=ip,
        )
        targets = recipients(db, only_no=leave.student_no)
        db.commit()
    except Exception:
        db.rollback()
        for path in snapshots:
            path.unlink(missing_ok=True)
        raise
    db.refresh(leave)

    # 批完通知学生。有意见就带上一句，学生不用点开表也能看到班导师说了什么
    # 批准也把待办了结了 —— 包括其他管理员收件箱里没来得及看的那条（先清再发）
    settle_topic(db, f"leave:{leave.id}")
    notify(
        db, background, targets, "请假申请已通过",
        f"你的{leave.leave_type}（{leave.start_at:%m-%d %H时} 起）已通过审核",
        level="timeSensitive",
        page="/leave?tab=record",
        topic=f"leave:{leave.id}",
    )
    return _to_response(leave)


@router.post("/{leave_id}/revoke", response_model=LeaveRequestResponse, summary="撤销已通过的请假申请")
def revoke_leave(
    leave_id: int,
    background: BackgroundTasks,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """管理员把一条已通过的申请撤了：状态变成「已撤销」，学生端不再显示审核意见

    撤销后这条单子不能再编辑、不再生成审批表（下载接口按状态拦）；它也不再能批、
    不能补签字 —— **撤销是终态，没有反向操作**。

    要发通知：申请人手里的表可能已经打印出去了，不喊一声他不会知道这张表作废了。
    """
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave:
        raise HTTPException(status_code=404, detail="请假记录不存在")
    if leave.status != "approved":
        raise HTTPException(status_code=400, detail="只有已通过的申请才能撤销")

    leave.status = STATUS_REVOKED
    log_operation(
        db, user, "撤销已通过的请假申请",
        target=f"{leave.student_no} {leave.student_name}",
        detail=f"{leave.leave_type}：{leave.start_at:%Y-%m-%d %H时} ~ {leave.end_at:%Y-%m-%d %H时}",
        ip=ip,
    )
    targets = recipients(db, only_no=leave.student_no)
    db.commit()
    db.refresh(leave)

    settle_topic(db, f"leave:{leave.id}")
    notify(
        db, background, targets, "请假申请已撤销",
        f"你的{leave.leave_type}（{leave.start_at:%m-%d %H时} 起）已被管理员撤销",
        level="timeSensitive",
        page="/leave?tab=record",
        topic=f"leave:{leave.id}",
    )
    return _to_response(leave)


@router.post("/batches/{batch_no}/revoke", summary="撤销整批已通过的代理请假（管理员）")
def revoke_batch(
    batch_no: str,
    background: BackgroundTasks,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """一批已通过的申请一起撤掉

    审核页一行就是一批，撤销也该一次撤一批 —— 只撤其中一个人的话，那一行的状态
    会变成「一半已撤销」，而这一行只有一格状态，显示不出这种情况。

    撤销是终态，没有反向操作；每人都要单独通知，因为他手里那张表已经作废了。
    """
    rows = _require_batch(db, batch_no)
    wrong = [row for row in rows if row.status != "approved"]
    if wrong:
        raise HTTPException(
            status_code=400,
            detail="这批里还有没通过的（或已经办结的），整批撤销要求全部为已通过",
        )

    for leave in rows:
        leave.status = STATUS_REVOKED
    log_operation(
        db, user, "撤销已通过的请假申请（整批）",
        target=f"{len(rows)} 名同学",
        detail=f"批号 {batch_no}；{rows[0].leave_type}："
               f"{rows[0].start_at:%Y-%m-%d %H时} ~ {rows[0].end_at:%Y-%m-%d %H时}",
        ip=ip,
    )
    db.commit()

    for leave in rows:
        settle_topic(db, f"leave:{leave.id}")
        notify(
            db, background, recipients(db, only_no=leave.student_no),
            "请假申请已撤销",
            f"你的{leave.leave_type}（{leave.start_at:%m-%d %H时} 起）已被管理员撤销",
            level="timeSensitive",
            page="/leave?tab=record",
            topic=f"leave:{leave.id}",
        )
    return {"message": f"已撤销 {len(rows)} 条", "count": len(rows)}


@router.post(
    "/{leave_id}/advisor-sign",
    response_model=LeaveRequestResponse,
    summary="补签字（批准时选了「暂不签字」之后）",
)
def advisor_sign_leave(
    leave_id: int,
    payload: LeaveAdvisorSignature,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """给一条已批准、当初没签字的请假记录补上签字

    单独开一个接口、而不是「再批一次」，是为了不碰 status / reviewer / 审核时间 ——
    补的是签字，不是重新审一遍。意见也顺带收，那时候没填的可以一起补上。

    **已经签过的一律 400**：快照语义下静默改写等于篡改已经发出去的那张表。
    """
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave:
        raise HTTPException(status_code=404, detail="请假记录不存在")
    # 代理批：一份签字、一个意见对整批生效。只补一条的话，同批的人手里会是
    # 「有的签了、有的没签」两套表，而他们交上去的是同一件事
    rows = _batch_rows(db, leave.batch_no) if leave.batch_no else [leave]
    for row in rows:
        if row.status != "approved":
            raise HTTPException(status_code=400, detail="仅审核通过的申请可以补签字")
        if row.advisor_sign_file:
            raise HTTPException(status_code=400, detail="该记录已有班导师签字")
    if not payload.advisor_sign_no.strip():
        raise HTTPException(status_code=400, detail="请选择签字人")

    snapshots: list[Path] = []
    try:
        for row in rows:
            snapshot = _save_advisor_signature(db, row, payload)
            if snapshot:
                snapshots.append(snapshot)
        log_operation(
            db, user, "补签班导师签字",
            target=(
                f"{len(rows)} 名同学（批号 {leave.batch_no}）"
                if leave.batch_no
                else f"{leave.student_no} {leave.student_name}"
            ),
            detail=f"班导师签字：{rows[0].advisor_sign_name or '暂不签字'}",
            ip=ip,
        )
        db.commit()
    except Exception:
        db.rollback()
        for path in snapshots:
            path.unlink(missing_ok=True)
        raise
    db.refresh(leave)
    return _to_response(leave)


@router.post(
    "/{leave_id}/college-sign",
    response_model=LeaveRequestResponse,
    summary="补学院意见或辅导员签字",
)
def college_sign_leave(
    leave_id: int,
    payload: LeaveCollegeSignature,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave:
        raise HTTPException(status_code=404, detail="请假记录不存在")
    # 代理批：一个意见、一份签字对整批生效（同补班导师签字那条口径）
    rows = _batch_rows(db, leave.batch_no) if leave.batch_no else [leave]
    for row in rows:
        if row.status != "approved":
            raise HTTPException(status_code=400, detail="仅审核通过的申请可以补学院意见")
        if row.college_sign_file:
            raise HTTPException(status_code=400, detail="该记录已有辅导员签字")
    if not payload.college_opinion.strip() and not payload.college_sign_no.strip():
        raise HTTPException(status_code=400, detail="请填写学院意见或选择签字人")

    snapshots: list[Path] = []
    try:
        for row in rows:
            snapshot = _save_college_signature(db, row, payload)
            if snapshot:
                snapshots.append(snapshot)
        log_operation(
            db, user, "补学院意见",
            target=(
                f"{len(rows)} 名同学（批号 {leave.batch_no}）"
                if leave.batch_no
                else f"{leave.student_no} {leave.student_name}"
            ),
            detail=f"辅导员签字：{rows[0].college_sign_name or '暂不签字'}",
            ip=ip,
        )
        db.commit()
    except Exception:
        db.rollback()
        for path in snapshots:
            path.unlink(missing_ok=True)
        raise
    db.refresh(leave)
    return _to_response(leave)


@router.post("/{leave_id}/reject", response_model=LeaveRequestResponse, summary="驳回请假申请")
def reject_leave(
    leave_id: int,
    payload: LeaveRejectRequest,
    background: BackgroundTasks,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    leave = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not leave:
        raise HTTPException(status_code=404, detail="请假记录不存在")
    _require_proxy_single(leave)
    require_accepted(leave)

    leave.status = "rejected"
    leave.reject_reason = payload.reason.strip()
    leave.reviewed_at = datetime.now()
    leave.reviewer_no = user.student_no
    leave.reviewer_name = display_name(db, user)
    log_operation(
        db, user, "驳回请假申请",
        target=f"{leave.student_no} {leave.student_name}",
        detail=f"理由：{payload.reason.strip()}",
        ip=ip,
    )
    targets = recipients(db, only_no=leave.student_no)
    db.commit()
    db.refresh(leave)

    settle_topic(db, f"leave:{leave.id}")
    notify(
        db, background, targets, "请假申请被驳回",
        f"理由：{clip(leave.reject_reason)}", level="timeSensitive",
        page="/leave?tab=record",
        topic=f"leave:{leave.id}",
    )
    return _to_response(leave)
