"""系统管理：仅管理员可用

（账号角色、重置密码、冻结、域外账号、资料下载、操作日志、数据体检）
"""

import os
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..config import BASE_DIR, settings
from ..database import get_db
from ..models import (
    AccessToken,
    EvPassRequest,
    FileAccessLog,
    IpBan,
    LeaveRequest,
    OperationLog,
    PasskeyCredential,
    Poll,
    PollBallotMark,
    PollBallotSubmission,
    PushSubscription,
    Resource,
    Student,
    TwoFactorChallenge,
    TwoFactorRecoveryCode,
    User,
)
from ..schemas import (
    AccountEventResponse,
    AdminUserLogsResponse,
    AdminUserResponse,
    FileAccessLogListResponse,
    FileAccessLogResponse,
    IpBanListResponse,
    IpBanRequest,
    OperationLogListResponse,
    ResetPasswordRequest,
    ResetPasswordResponse,
    RoleUpdateRequest,
    WatermarkExtractResponse,
    DataHealthResponse,
    OrphanCleanupRequest,
    OrphanCleanupResponse,
    AboutAdminResponse,
    AboutMember,
    AboutSettingsUpdate,
    WeatherBannerResponse,
    WeatherBannerSettingsUpdate,
    OpsConfigResponse,
    OpsConfigSaved,
    OpsConfigUpdate,
    NotifyActionResponse,
    NotifySettingsResponse,
    NotifySettingsUpdate,
    EmailForceRequest,
    WeatherForceRequest,
    UpdateCheckResponse,
)
from ..services import token_guard
from ..services import (
    account_events,
    account_name,
    account_operations,
    add_invisible_watermark,
    add_resource,
    ban_ip,
    clear_failures,
    get_active_ban,
    default_password,
    delete_resource,
    reorder_categories,
    TOKEN_SOURCE_ATTENDANCE_SHEET,
    TOKEN_SOURCE_CHECKIN_SHEET,
    TOKEN_SOURCE_ANNOUNCEMENT,
    TOKEN_SOURCE_CERTIFICATE,
    TOKEN_SOURCE_COLLECTION,
    TOKEN_SOURCE_EV_APPLY,
    TOKEN_SOURCE_EV_COPY,
    TOKEN_SOURCE_EV_LICENSE,
    TOKEN_SOURCE_EV_PROMISE,
    TOKEN_SOURCE_EXPORT,
    TOKEN_SOURCE_LEAVE,
    TOKEN_SOURCE_LEAVE_PROOF,
    TOKEN_SOURCE_POLL_BALLOT,
    TOKEN_SOURCE_POLL_TALLY,
    TOKEN_SOURCE_STUDENT_REMARK,
    extract_watermarks,
    list_all_resources,
    list_share_links,
    log_operation,
    parse_watermark_token,
    reorder_category,
    verify_watermark_token,
    revoke_share_link,
    scope_label,
    signer_name,
    unban_ip,
    update_resource,
)
from ..services.about_service import (
    committee_members,
    get_settings as about_settings,
    parse_order as parse_about_order,
    put_settings as put_about_settings,
)
from ..services import notify_admin_service, runtime_config, update_service, weather_notify_service, weather_service
from ..services.ballot_pdf_service import (
    check_code_matches,
    generate_ballot_pdf,
    parse_check_code,
    tally_report_path,
)
from ..services.material_check_service import (
    KIND_EV_PASS_FORM,
    KIND_EV_PROMISE,
    KIND_LEAVE_FORM,
    KIND_CERTIFICATE_RESULT,
    KIND_SUBMISSION_RESULT,
    UPLOADED_RESULT_KINDS,
    ATTENDANCE_CHECK_KINDS,
    ADMIN_MATERIAL_CHECK_KINDS,
    MATERIAL_CHECK_KINDS,
    build_ev_pass_form_pdf,
    build_ev_promise_pdf,
    build_leave_form_pdf,
    diff_material_snapshots,
    ev_pass_form_snapshot,
    ev_promise_snapshot,
    leave_form_snapshot,
    load_material_snapshot,
    mark_pdf_revoked,
    material_version_and_code,
)
from ..services.poll_service import ballot_candidates, ballot_config
from ..services.data_health_service import check_data as data_health
from ..services.file_health_service import cleanup_orphans
from ..services.student_photo_service import (
    photo_path, photo_response, remove_photo, save_photo, sign_photo_path,
)
from ..utils.human_size import human_size
from ..utils.ip import normalize_target, parse_cidrs, parse_network, target_matches
from ..utils.security import hash_password, validate_password
from .deps import admin_required, committee_required, get_client_ip, is_admin
from .space import reconcile_archive_accounts

router = APIRouter(prefix="/api/admin", tags=["系统管理"])

ROLES = ("student", "committee", "admin")
ROLE_LABELS = {"student": "普通学生", "committee": "班委", "admin": "管理员"}

# 域外账号的头像存放目录（容器内 /app/data/avatars，启动时由 main.py 创建）
AVATAR_DIR = Path(os.environ.get("AVATAR_DIR") or (BASE_DIR / "data" / "avatars"))
ALLOWED_AVATAR_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"}
MAX_AVATAR_SIZE = 2 * 1024 * 1024  # 2MB，头像不需要更大
# 域外账号登录名：不能有空白字符，否则登录时 strip 过就对不上了
EXTERNAL_LOGIN_NAME_MAX = 20  # 与 users.student_no 的字段长度一致

def _save_avatar(file: UploadFile) -> str:
    """把上传的头像写到磁盘，返回裸文件名（库里只存文件名，不存路径）

    后缀走白名单、文件名用 UUID —— 与请假证明、公告 PDF 的做法保持一致。
    """
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_AVATAR_EXTENSIONS:
        allowed = " / ".join(sorted(e.lstrip(".") for e in ALLOWED_AVATAR_EXTENSIONS))
        raise HTTPException(status_code=400, detail=f"头像只支持 {allowed} 格式")

    content = file.file.read()
    if not content:
        raise HTTPException(status_code=400, detail="头像文件不能为空")
    if len(content) > MAX_AVATAR_SIZE:
        raise HTTPException(status_code=400, detail="头像不能超过 2MB")

    safe_name = f"{uuid.uuid4().hex}{ext}"
    (AVATAR_DIR / safe_name).write_bytes(content)
    return safe_name


def _remove_avatar(file_name: str | None) -> None:
    """删头像文件。文件已经不在了也不报错（手工清理过、换过盘都可能）"""
    if not file_name:
        return
    try:
        (AVATAR_DIR / os.path.basename(file_name)).unlink(missing_ok=True)
    except OSError:
        pass


def _save_sign_photo(file: UploadFile) -> str:
    """落盘域外账号的签字图，返回裸文件名

    复用学生照片那套校验（后缀白名单 / 10MB / 非空），文件也存在 data/photos ——
    域外账号没有 Student 行，但图放同一处，将来办件往 Word 里插签字时两边取法一样。
    save_photo 抛的是 ValueError 且文案是照照片写的（「照片不能超过 10MB」），
    这里转成 400 并换成签字的说法（api/sign_photos.py 的上传接口是同样的处理）。
    """
    try:
        return save_photo(file)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e).replace("照片", "签字图片"))


def _clean_login_name(raw: str) -> str:
    """规范并校验域外账号的登录名"""
    login_name = (raw or "").strip()
    if not login_name:
        raise HTTPException(status_code=400, detail="登录名不能为空")
    if len(login_name) > EXTERNAL_LOGIN_NAME_MAX:
        raise HTTPException(status_code=400, detail=f"登录名不能超过 {EXTERNAL_LOGIN_NAME_MAX} 个字符")
    if any(c.isspace() for c in login_name):
        raise HTTPException(status_code=400, detail="登录名不能包含空格")
    return login_name


def _clean_display_name(raw: str) -> str:
    """规范并校验展示用户名"""
    name = (raw or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="展示用户名不能为空")
    if len(name) > 50:
        raise HTTPException(status_code=400, detail="展示用户名不能超过 50 个字符")
    return name


def _check_role(role: str) -> str:
    if role not in ROLES:
        raise HTTPException(
            status_code=400,
            detail="角色只能是 " + " / ".join(f"{r}（{ROLE_LABELS[r]}）" for r in ROLES),
        )
    return role


def _check_password(raw: str) -> str:
    """域外账号的密码由管理员直接指定，规则与用户自己改密时一致"""
    try:
        return validate_password(raw, "密码")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _get_external_user(db: Session, login_name: str) -> User:
    """按登录名取域外账号；不存在或不是域外账号都报错"""
    target = db.query(User).filter(User.student_no == login_name).first()
    if not target:
        raise HTTPException(status_code=404, detail="账号不存在")
    if not target.is_external:
        raise HTTPException(status_code=400, detail="这是学生账号，不能在域外账号里操作")
    return target


def _get_user(db: Session, login_name: str) -> User:
    """按登录名取账号，不区分类别（冻结、查日志两种账号都要管）"""
    target = db.query(User).filter(User.student_no == login_name).first()
    if not target:
        raise HTTPException(status_code=404, detail="账号不存在")
    return target


def _revoke_all_tokens(db: Session, target: User) -> int:
    """吊销某账号全部还没失效的访问令牌，返回吊销条数

    管理员的两个「应急开关」——吊销所有会话、重置密码——都要顺手调它。
    令牌是**长期凭据**，光把 session_epoch +1 或者改掉密码都踢不掉它，
    漏了这一步等于应急开关有个洞：管理员以为人已经被清出去了，
    攻击者手上的令牌却还能以那个账号的名义读数据、提交申请。

    用 update 而不是逐行赋值的两行理由：一次 SQL 就够，且 synchronize_session=False
    —— 这些对象本次请求用不到，没必要让 session 挨个同步。
    """
    count = (
        db.query(AccessToken)
        .filter(AccessToken.user_id == target.id, AccessToken.revoked_at.is_(None))
        .update({AccessToken.revoked_at: datetime.now()}, synchronize_session=False)
    )
    from .space import clear_dav_auth_cache
    clear_dav_auth_cache()
    return count


@router.get("/users", response_model=list[AdminUserResponse], summary="账号列表")
def list_users(_: User = Depends(admin_required), db: Session = Depends(get_db)):
    rows = (
        db.query(User, Student)
        .outerjoin(Student, Student.student_no == User.student_no)
        .order_by(User.student_no)
        .all()
    )
    return [
        AdminUserResponse(
            student_no=user.student_no,
            # 域外账号用自定义展示名，学生账号用学生姓名
            name=account_name(db, user),
            role=user.role or "student",
            must_change_password=user.must_change_password,
            is_external=bool(user.is_external),
            has_id_card=bool(student and (student.id_card or "").strip()),
            has_avatar=bool(user.is_external and user.avatar),
            has_sign_photo=bool(user.is_external and user.sign_photo),
            last_login_at=user.last_login_at,
            last_login_ip=user.last_login_ip,
            is_frozen=bool(user.is_frozen),
            two_factor_method=user.two_factor_method or "",
            is_league_member=bool(student and (student.political_status or "") == "共青团员"),
        )
        for user, student in rows
    ]


@router.put("/users/{student_no}/role", summary="设置角色")
def set_role(
    student_no: str,
    payload: RoleUpdateRequest,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    if payload.role not in ROLES:
        raise HTTPException(
            status_code=400,
            detail="角色只能是 " + " / ".join(f"{r}（{ROLE_LABELS[r]}）" for r in ROLES),
        )
    target = db.query(User).filter(User.student_no == student_no).first()
    if not target:
        raise HTTPException(status_code=404, detail="账号不存在")
    # 管理员把自己降权后就再也改不回来了，只能另找一位管理员
    if target.student_no == user.student_no and payload.role != "admin":
        raise HTTPException(status_code=400, detail="不能降低自己的权限，请让另一位管理员操作")
    if target.role == payload.role:
        return {"message": "角色未变化"}

    old_label = ROLE_LABELS.get(target.role or "student", target.role)
    target.role = payload.role
    # 权限变了，旧会话不能继续带着旧角色用下去：代次 +1 让所有 cookie 当场失效，
    # 访问令牌也一并吊销（令牌是长期凭据，session_epoch 管不到）。
    target.session_epoch = (target.session_epoch or 0) + 1
    revoked_tokens = _revoke_all_tokens(db, target)
    # target 写全「学号 姓名」，与其它 20 来处保持一致 —— 账号日志的「被操作记录」
    # 就是按这个格式反查的（见 user_logs）。只写学号的话新记录得靠那条兜底条件才查得到
    log_operation(
        db, user, "修改角色", target=f"{student_no} {account_name(db, target)}",
        detail=(
            f"{old_label} → {ROLE_LABELS[payload.role]}；已下线所有会话"
            + (f"，吊销 {revoked_tokens} 个访问令牌" if revoked_tokens else "")
        ),
        ip=ip,
    )
    db.commit()
    reconcile_archive_accounts()
    return {"message": "角色已更新，该账号的所有会话已下线"}


@router.post(
    "/users/{student_no}/reset-password",
    response_model=ResetPasswordResponse,
    summary="重置密码",
)
def reset_password(
    student_no: str,
    payload: ResetPasswordRequest | None = None,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """两种账号，两种重置方式：

    - 学生账号：重置成「身份证号后 6 位」并重新要求首次登录改密。
      没有身份证号的退回学号后 6 位，那种情况下接口会把密码回带给管理员，
      好让管理员转告学生（学号后 6 位本来就不是秘密）。
      这里会忽略请求体里的密码 —— 学生账号不允许管理员指定密码。
    - 域外账号：没有身份证号可依据，由管理员在请求体里直接指定新密码，
      设完即可用、不再要求首次登录改密。
    """
    target = db.query(User).filter(User.student_no == student_no).first()
    if not target:
        raise HTTPException(status_code=404, detail="账号不存在")

    if target.is_external:
        if not payload or not payload.password:
            raise HTTPException(status_code=400, detail="请为域外账号指定新密码")
        password = payload.password
        new_hash, new_salt = hash_password(password)
        target.password_hash = new_hash
        target.password_salt = new_salt
        # 密码是管理员当场定的、能当面告知，再强迫改一次没有意义
        target.must_change_password = False
        # 改密码踢不掉已经签发的访问令牌，这里必须显式吊销
        revoked_tokens = _revoke_all_tokens(db, target)
        log_operation(
            db, user, "重置密码", target=f"{student_no} {account_name(db, target)}",
            detail="域外账号，由管理员指定新密码", ip=ip,
        )
        db.commit()
        return ResetPasswordResponse(
            message=(
                f"密码已重置，新密码即刻可用（同时吊销了 {revoked_tokens} 个访问令牌）"
                if revoked_tokens
                else "密码已重置，新密码即刻可用"
            )
        )

    student = db.query(Student).filter(Student.student_no == student_no).first()
    if not student:
        raise HTTPException(status_code=404, detail="账号不存在")

    password, is_fallback = default_password(student)
    new_hash, new_salt = hash_password(password)
    target.password_hash = new_hash
    target.password_salt = new_salt
    target.must_change_password = True  # 重置后第一次登录仍要改密码

    # 同域外账号那条：改密码踢不掉已签发的访问令牌
    revoked_tokens = _revoke_all_tokens(db, target)
    log_operation(
        db, user, "重置密码", target=f"{student_no} {student.name}",
        detail="无身份证号，重置为学号后 6 位" if is_fallback else "重置为身份证号后 6 位",
        ip=ip,
    )
    db.commit()
    return ResetPasswordResponse(
        message=(
            "已重置为原始密码，该生下次登录需修改密码"
            + (f"（同时吊销了 {revoked_tokens} 个访问令牌）" if revoked_tokens else "")
        ),
        password=password if is_fallback else None,
        fallback=is_fallback,
    )


# ---------- 冻结 / 解冻 ----------
# 冻结 = 禁止登录 + 已登录的会话下一个请求就 401。
# 前者拦在 auth.login，后者拦在 deps.get_current_user —— 只有那两处，
# 别在别的接口里再补判断（补了就会漏，那两个点才是必经之路）。


@router.post("/users/{student_no}/freeze", summary="冻结账号")
def freeze_user(
    student_no: str,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """冻结学生账号和域外账号都行（_get_user 不区分类别）

    不需要额外判断「是不是最后一个未冻结的管理员」——下面那道「不能冻自己」
    已经把它盖住了，理由是：
      调用者此刻**必定是未冻结的管理员**（admin_required 查的是库里的实时角色，
       冻结的账号在 get_current_user 里就被 401 挡掉，根本进不到这个函数），
      而它冻不了自己，所以冻完任何一个目标之后，系统里至少还剩它这一个
       未冻结管理员。目标不是自己、又是个管理员时，未冻结管理员必然 ≥ 2 个，
      「冻完就没管理员了」这种情况不可能出现。
    """
    target = _get_user(db, student_no)

    # 冻自己 = 下一步自己的会话就被踢掉，再想解冻都没人操作得了
    if target.student_no == user.student_no:
        raise HTTPException(status_code=400, detail="不能冻结当前登录的账号")

    # 重复点不报错：两个管理员同时点一下不该弹红字，也不该记两条日志
    if target.is_frozen:
        return {"message": "该账号已是冻结状态"}

    target.is_frozen = True
    # 冻结是「立刻停用」：旧 cookie 下次请求会被 is_frozen 挡住，但如果不加代次，
    # 解冻后那张旧 cookie 又会活过来。所以和吊销会话一样代次 +1、令牌一并作废。
    target.session_epoch = (target.session_epoch or 0) + 1
    revoked_tokens = _revoke_all_tokens(db, target)
    log_operation(
        db, user, "冻结账号", target=f"{student_no} {account_name(db, target)}",
        detail=(
            "已下线所有会话"
            + (f"，吊销 {revoked_tokens} 个访问令牌" if revoked_tokens else "")
        ),
        ip=ip,
    )
    db.commit()
    reconcile_archive_accounts()
    return {"message": "已冻结，该账号的所有会话已下线"}


@router.post("/users/{student_no}/unfreeze", summary="解冻账号")
def unfreeze_user(
    student_no: str,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    target = _get_user(db, student_no)
    if not target.is_frozen:
        return {"message": "该账号本来就是未冻结状态"}

    target.is_frozen = False
    log_operation(
        db, user, "解冻账号", target=f"{student_no} {account_name(db, target)}", ip=ip,
    )
    db.commit()
    reconcile_archive_accounts()
    return {"message": "已解冻"}


@router.delete(
    "/users/{student_no}/passkeys", summary="清除该账号的全部通行密钥"
)
def clear_user_passkeys(
    student_no: str,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """换手机、丢了手机又没开云同步时的退路：清掉之后用密码登录即可

    只删通行密钥，不动密码、不踢会话 —— 通行密钥是「多一种进门方式」，
    清掉它不会让正在用的人掉线，也不会让账号失去密码登录能力。
    """
    target = _get_user(db, student_no)
    deleted = (
        db.query(PasskeyCredential)
        .filter(PasskeyCredential.user_id == target.id)
        .delete(synchronize_session=False)
    )
    log_operation(
        db, user, "清除通行密钥", target=f"{student_no} {account_name(db, target)}",
        detail=f"共 {deleted} 把" if deleted else "本来就没有",
        ip=ip,
    )
    db.commit()
    return {"message": f"已清除 {deleted} 把通行密钥", "deleted": deleted}


@router.delete("/users/{student_no}/2fa", summary="清除该账号的二次验证")
def clear_user_two_factor(
    student_no: str,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """手机丢了、验证器又没备份恢复码时的退路：关掉之后用密码登录即可

    只清二次验证相关的数据，不动密码、不踢会话 —— 和清除通行密钥同理，
    这是「少一道门槛」，不是「让账号下线」。
    待确认的开启挑战和正在等待校验的登录挑战一并删掉：留着的话，
    用户下一次输入的码会因为「设置已变化」被拒，反而更困惑。
    """
    target = _get_user(db, student_no)
    had_method = target.two_factor_method or ""
    target.two_factor_method = ""
    target.totp_secret = ""
    target.totp_last_step = 0
    db.query(TwoFactorRecoveryCode).filter(
        TwoFactorRecoveryCode.user_id == target.id
    ).delete(synchronize_session=False)
    db.query(TwoFactorChallenge).filter(
        TwoFactorChallenge.user_id == target.id
    ).delete(synchronize_session=False)
    log_operation(
        db, user, "清除二次验证", target=f"{student_no} {account_name(db, target)}",
        detail={"email": "电子邮件验证码", "totp": "身份验证器"}.get(had_method, "本来就没开"),
        ip=ip,
    )
    db.commit()
    return {"message": "已清除二次验证", "was_enabled": bool(had_method)}


def _token_item(row: AccessToken) -> dict:
    """令牌行给管理端看的字段。**不带明文、不带 hash**（明文签完就取不回来了）"""
    return {
        "id": row.id,
        "name": row.name,
        "prefix": row.prefix,
        # 权限范围：管理员据此看出「这个学生给自己签了班委权限的令牌」
        "scope": row.scope or "student",
        "created_at": row.created_at,
        "expires_at": row.expires_at,
        "last_used_at": row.last_used_at,
        "revoked_at": row.revoked_at,
        "active": row.revoked_at is None
        and (row.expires_at is None or row.expires_at > datetime.now()),
    }


@router.get("/users/{student_no}/tokens", summary="看某个学生的访问令牌（仅管理员）")
def list_user_tokens(
    student_no: str,
    _: User = Depends(admin_required),
    db: Session = Depends(get_db),
):
    """管理员视角的令牌清单：谁有几把、哪把还在用、权限多大

    学生自己那页只能看自己的，出了问题管理员需要一个能查的地方 —— 但这里
    **只给元信息**：明文签名完就取不回来，hash 更不该出网。
    """
    target = _get_user(db, student_no)
    rows = (
        db.query(AccessToken)
        .filter(AccessToken.user_id == target.id)
        .order_by(AccessToken.created_at.desc())
        .all()
    )
    return {"items": [_token_item(row) for row in rows]}


@router.delete("/users/{student_no}/tokens/{token_id}", summary="吊销某个学生的一把令牌（仅管理员）")
def revoke_user_token(
    student_no: str,
    token_id: int,
    request: Request,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
):
    """只吊销这一把。学生自己的正常脚本不该跟着陪葬

    「吊销所有会话」那种一刀切留给泄密应急；这里针对的是「就这一把不太对」。
    属于别的账号的 id 一律 404，不告诉试探的人「这把存在，只是不归你管」。
    """
    target = _get_user(db, student_no)
    row = (
        db.query(AccessToken)
        .filter(AccessToken.id == token_id, AccessToken.user_id == target.id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="令牌不存在")
    if row.revoked_at is not None:
        raise HTTPException(status_code=400, detail="这把令牌已经吊销了")

    row.revoked_at = datetime.now()
    log_operation(
        db, user, "吊销访问令牌",
        target=f"{student_no} {account_name(db, target)}",
        detail=f"备注：{row.name or '（未命名）'}，前缀 {row.prefix}，权限 {row.scope or 'student'}",
        ip=get_client_ip(request),
    )
    db.commit()
    return {"message": "已吊销"}


@router.post("/users/{student_no}/revoke-sessions", summary="吊销该账号的所有会话")
def revoke_sessions(
    student_no: str,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """把这个账号在所有设备上的登录一次性踢掉，但**不禁止它重新登录**

    用途是「密码可能泄露了，先把所有设备登出」这类不想停用账号的场合。
    和冻结的区别：冻结是禁止登录（is_frozen），这个是允许登录、只让已签发的 cookie 作废。

    会话是签名 Cookie、服务端没有会话表，所以这里不是去删什么记录，而是把
    session_epoch +1；deps.get_current_user 每次请求拿 cookie 里的代次和这一列比对，
    对不上的下一个请求就 401。全部设备一起生效，不用挨个通知。
    """
    target = _get_user(db, student_no)

    # 不拦「吊销自己」：管理员怀疑自己的会话被蹭了同样需要这个操作，
    # 代价只是自己也被踢下线、重新登录一遍而已，不像冻结自己那样会锁死系统
    target.session_epoch = (target.session_epoch or 0) + 1
    # 访问令牌是长期凭据，session_epoch 管不到它，必须显式吊销 ——
    # 否则这个应急开关对「令牌泄露」这种最常见的情形恰好是失效的
    revoked_tokens = _revoke_all_tokens(db, target)
    log_operation(
        db, user, "吊销会话", target=f"{student_no} {account_name(db, target)}",
        detail=f"同时吊销 {revoked_tokens} 个访问令牌" if revoked_tokens else "",
        ip=ip,
    )
    db.commit()
    return {
        "message": (
            f"已吊销该账号的全部会话，并吊销 {revoked_tokens} 个访问令牌"
            if revoked_tokens
            else "已吊销该账号的全部会话"
        )
    }


@router.get(
    "/users/{student_no}/logs",
    response_model=AdminUserLogsResponse,
    summary="某个账号的日志",
)
def user_logs(
    student_no: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    target_page: int = Query(1, ge=1),
    target_page_size: int = Query(20, ge=1, le=200),
    _: User = Depends(admin_required),
    db: Session = Depends(get_db),
):
    """三块内容：

    - 操作日志：这个账号**作为操作人**留下的全部记录，分页
    - 被操作记录：这个账号**作为操作对象**的记录（别人重置他的密码、改他的
      角色、改他的学生信息、审批他的申请……），分页
    - 账号事件：这个账号最近 7 天的登录 / 自行改密

    事件那块只能查到本功能上线之后 —— 之前这两种行为压根没入库，
    不存在的历史补不回来（不是漏查，是从来没有）。
    """
    target = _get_user(db, student_no)

    # 操作日志与账号事件走 log_service 的共用查询 —— 「我的日志」（api/auth.py）
    # 用的是同一份，两边的口径不会各走各的
    op_total, op_items = account_operations(db, student_no, page, page_size)

    # 被操作记录：以这个账号为**对象**的操作。
    # 匹配两种情况：
    # 1) target 字段：格式是「学号 姓名」（见各处 log_operation 调用的约定）
    #    第 2 个条件（裸学号）为历史数据保留：老版本的「修改角色」只写学号没写姓名。
    # 2) target_student_nos 字段：批量操作时写入的 JSON 学号数组，
    #    比如导出申请一次涉及 N 人，每个学生查被操作记录时都能通过这个字段匹配到。
    # LIKE 里的 % 和 _ 要转义：域外账号的登录名允许带下划线（demo_teacher 之类），
    # 不转义的话 _ 会当通配符，把 teacherXli 的记录也拉进来
    escaped_no = student_no.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    targeted = db.query(OperationLog).filter(
        or_(
            OperationLog.target == student_no,
            OperationLog.target.like(f"{escaped_no} %", escape="\\"),
            # target_student_nos 是 JSON 数组字符串，形如 ["20260000001","20260000002"]
            # 用 "学号" 包含匹配——学号是纯数字且长度固定，不会误匹配
            OperationLog.target_student_nos.like(f'%"{escaped_no}"%', escape="\\"),
        )
    )
    targeted_total = targeted.count()
    targeted_items = (
        targeted.order_by(OperationLog.id.desc())
        .offset((target_page - 1) * target_page_size)
        .limit(target_page_size)
        .all()
    )

    event_total, event_items, since = account_events(db, student_no)

    return AdminUserLogsResponse(
        student_no=student_no,
        name=account_name(db, target),
        operations=OperationLogListResponse(total=op_total, items=op_items),
        targeted=OperationLogListResponse(total=targeted_total, items=targeted_items),
        events=[AccountEventResponse.model_validate(e) for e in event_items],
        events_total=event_total,
        events_since=since,
    )


# ---------- 域外账号 ----------
# 不属于本班学生、也不在学生名单里的账号（老师、协助人员等）。
# 它只是在 users 表里多一行，学生表完全不动，所以点名、筛选、统计都不受影响。


@router.post("/external-users", summary="新建域外账号")
def create_external_user(
    login_name: str = Form(..., description="登录名（就是登录时填在学号那一栏的东西）"),
    display_name: str = Form(..., description="展示用户名（姓名、水印都用它）"),
    password: str = Form(..., description="初始密码"),
    role: str = Form("student", description="等效权限"),
    avatar: UploadFile | None = File(None, description="头像，可选"),
    sign_photo: UploadFile | None = File(None, description="签字图，可选"),
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    login_name = _clean_login_name(login_name)
    display_name = _clean_display_name(display_name)
    _check_role(role)
    password = _check_password(password)

    # 登录名必须唯一：学生学号也占着这个位置，撞上了那个学生就登不进自己的账号
    if db.query(User).filter(User.student_no == login_name).first():
        raise HTTPException(status_code=400, detail=f"登录名「{login_name}」已被占用，请换一个")

    avatar_name = _save_avatar(avatar) if avatar and avatar.filename else None
    sign_name = _save_sign_photo(sign_photo) if sign_photo and sign_photo.filename else None
    new_hash, new_salt = hash_password(password)
    db.add(
        User(
            student_no=login_name,
            password_hash=new_hash,
            password_salt=new_salt,
            # 密码是管理员当场定的、能当面告知，再强迫改一次没有意义
            must_change_password=False,
            role=role,
            display_name=display_name,
            avatar=avatar_name,
            sign_photo=sign_name,
            is_external=True,
        )
    )
    log_operation(
        db, user, "新建域外账号", target=f"{login_name} {display_name}",
        detail=f"角色：{ROLE_LABELS[role]}", ip=ip,
    )
    if sign_name:
        # 动作名与学生签字图那条链路一致，于是日志页按动作搜「签字」两边都搜得到
        log_operation(db, user, "上传签字图片", target=f"{login_name} {display_name}", ip=ip)
    try:
        db.commit()
    except Exception:
        # 写库没成功就别把头像、签字文件留在磁盘上
        db.rollback()
        _remove_avatar(avatar_name)
        remove_photo(sign_name)
        raise
    reconcile_archive_accounts()
    return {"message": "域外账号已创建"}


@router.put("/external-users/{login_name}", summary="修改域外账号")
def update_external_user(
    login_name: str,
    display_name: str = Form(...),
    role: str = Form(...),
    remove_avatar: bool = Form(False, description="是否删掉现有头像"),
    avatar: UploadFile | None = File(None, description="新头像，可选；传了就换掉旧的"),
    remove_sign_photo: bool = Form(False, description="是否删掉现有签字图"),
    sign_photo: UploadFile | None = File(None, description="新签字图，可选；传了就换掉旧的"),
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    target = _get_external_user(db, login_name)
    display_name = _clean_display_name(display_name)
    _check_role(role)

    if target.student_no == user.student_no and role != "admin":
        raise HTTPException(status_code=400, detail="不能降低自己的权限，请让另一位管理员操作")

    changes: list[str] = []
    if target.display_name != display_name:
        changes.append(f"展示名：{target.display_name or '（空）'} → {display_name}")
        target.display_name = display_name
    if target.role != role:
        old_label = ROLE_LABELS.get(target.role or "student", target.role)
        changes.append(f"角色：{old_label} → {ROLE_LABELS[role]}")
        target.role = role

    old_avatar = target.avatar
    new_avatar = None
    stale_avatar = None  # 落库成功之后要删掉的旧文件
    if avatar and avatar.filename:
        new_avatar = _save_avatar(avatar)
        target.avatar = new_avatar
        stale_avatar = old_avatar
        changes.append("更换头像")
    elif remove_avatar and old_avatar:
        target.avatar = None
        stale_avatar = old_avatar
        changes.append("删除头像")

    # 签字图和头像走同一套：新文件先落盘 → 改字段 → 提交成功后才删旧文件。
    # 但日志单开动作名（与学生签字图那两个动作同名），于是日志页按动作搜「签字」
    # 两条链路都搜得到 —— 「修改域外账号」的 detail 是搜不出来的
    old_sign = target.sign_photo
    new_sign = None
    stale_sign = None
    sign_action = None
    if sign_photo and sign_photo.filename:
        new_sign = _save_sign_photo(sign_photo)
        target.sign_photo = new_sign
        stale_sign = old_sign
        sign_action = "上传签字图片"
    elif remove_sign_photo and old_sign:
        target.sign_photo = None
        stale_sign = old_sign
        sign_action = "删除签字图片"

    # 只改了签字图时 changes 是空的，但**不能**在这里早返回：上面那张图已经落盘了，
    # 回一句「没有改动」会让它变成谁都不引用的孤儿
    if not changes and not sign_action:
        return {"message": "没有改动"}

    if changes:
        log_operation(
            db, user, "修改域外账号", target=f"{login_name} {target.display_name}",
            detail="；".join(changes), ip=ip,
        )
    if sign_action:
        log_operation(
            db, user, sign_action, target=f"{login_name} {target.display_name}",
            detail="替换了原有签字" if sign_action == "上传签字图片" and old_sign else "",
            ip=ip,
        )
    try:
        db.commit()
    except Exception:
        db.rollback()
        _remove_avatar(new_avatar)
        remove_photo(new_sign)
        raise
    reconcile_archive_accounts()
    # 只有换了新的、或者明确要求清空时才删旧文件。
    # 改个名字那种「没动头像/签字」的编辑绝不能删 —— 库里那一列还指着这个文件
    _remove_avatar(stale_avatar)
    remove_photo(stale_sign)
    return {"message": "已保存"}


@router.delete("/external-users/{login_name}", summary="删除域外账号")
def delete_external_user(
    login_name: str,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    target = _get_external_user(db, login_name)
    if target.student_no == user.student_no:
        raise HTTPException(status_code=400, detail="不能删除当前登录的账号")

    log_operation(
        db, user, "删除域外账号",
        target=f"{login_name} {account_name(db, target)}", ip=ip,
    )
    # 推送订阅跟着账号走，账号没了就别再往下推
    db.query(PushSubscription).filter(PushSubscription.student_no == login_name).delete()
    # 两个文件名都要在 db.delete 之前读出来，删完这行对象上就读不到了
    avatar_name = target.avatar
    sign_name = target.sign_photo
    db.delete(target)
    db.commit()
    reconcile_archive_accounts()
    # 提交成功后再删文件
    _remove_avatar(avatar_name)
    remove_photo(sign_name)
    return {"message": "已删除"}


@router.get("/external-users/{login_name}/sign-photo", summary="取域外账号的签字图（仅管理员）")
def get_external_sign_photo(
    login_name: str,
    _: User = Depends(admin_required),
    db: Session = Depends(get_db),
):
    """域外账号的签字图**只有管理员能取**

    域外账号本人、学生、班委一律 403（admin_required 就挡住了）—— 签字是审批落款
    用的，不拿去给谁看。地址固定而图会随替换改变，所以 no-store，绝不能缓存。
    """
    target = _get_external_user(db, login_name)
    if not target.sign_photo:
        raise HTTPException(status_code=404, detail="该账号还没有签字图片")
    if not photo_path(target.sign_photo).exists():
        # 库里指着文件、盘上却没有（手工清过盘）：不判的话 FileResponse 会 500
        raise HTTPException(status_code=404, detail="签字图片文件丢失")
    return photo_response(target.sign_photo, cache="no-store")


@router.get("/logs", response_model=OperationLogListResponse, summary="操作日志")
def list_logs(
    _: User = Depends(admin_required),
    operator: str | None = Query(None, description="按操作人姓名或学号模糊搜索"),
    action: str | None = Query(None, description="按动作模糊搜索"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = db.query(OperationLog)
    if operator:
        query = query.filter(
            or_(
                OperationLog.operator_name.like(f"%{operator}%"),
                OperationLog.operator_no.like(f"%{operator}%"),
            )
        )
    if action:
        query = query.filter(OperationLog.action.like(f"%{action}%"))

    total = query.count()
    items = (
        query.order_by(OperationLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {"total": total, "items": items}


@router.delete("/logs", summary="清空操作日志")
def clear_logs(
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """删除全部操作日志，**然后补一条「清空了日志」**

    清空本身也是要留痕的动作 —— 否则日志突然变空之后谁也说不清是清过、
    还是库出问题了。清掉了多少条写进 detail，两次清空之间对得上账。

    顺序是先删后写，`query.delete()` 是立即执行的批量删除（不是挂到 flush 上），
    所以补的那条不会被自己删掉。
    """
    deleted = db.query(OperationLog).delete()
    log_operation(db, user, "清空了日志", detail=f"清空前共 {deleted} 条", ip=ip)
    db.commit()
    return {"message": f"已清空 {deleted} 条日志", "deleted": deleted}


# ==================== IP 封禁 ====================
# 自动封禁（登录失败触发，见 api/auth.py 的 _reject）不写 operation_logs ——
# log_service 的章程是「内容变更 + 有人主动做出的动作」，自动封禁两者都不是。
# 它的留痕由 ip_bans 行本身（reason 里写着失败次数）+ stdout 的 [封禁] 行承担。
# 附带好处：「清空日志」不会把自动封禁的记录一起抹掉。
# 管理员的手动封禁 / 解封是人的动作，照常记日志。


@router.get("/ip-bans", response_model=IpBanListResponse, summary="封禁中的 IP 列表")
def list_ip_bans(
    user: User = Depends(admin_required),
    target: str | None = Query(None, description="按 IP 或网段模糊搜索"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """只列**生效中**的封禁（过期行在 SQL 里过滤掉）。

    过期行留在表里不清：清的理由只有「列表好看」，
    而清的动作要么放在 GET 里（写库还忘了 commit 就静默无效，没人会注意），
    要么加一堆定时任务。启动时 purge 一次已经够，平时让它们躺着不影响任何判定。
    """
    now = datetime.now()
    query = db.query(IpBan).filter(
        (IpBan.expires_at.is_(None)) | (IpBan.expires_at > now)
    )
    if target:
        query = query.filter(IpBan.target.like(f"%{target}%"))

    total = query.count()
    items = (
        query.order_by(IpBan.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {"total": total, "items": items, "self_ip": ip}


@router.get("/rate-limits", summary="令牌限流现状（仅管理员）")
def read_rate_limits(
    _: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """当前这一分钟内，哪些令牌 / 哪些来源 IP 已经被限流计数占了多少

    **这不是封禁**：令牌限速是 60 秒固定窗口，过窗自动恢复，没有「解除」这个动作，
    也不进 ip_bans 表。后台把它和封禁分开显示，免得有人以为需要手动解封。

    令牌条目在这里补上「谁的、什么权限」以及当前有效/已吊销/已过期状态，
    后台据此提供直接吊销；IP 条目标注是否已进持久封禁区（含网段命中）以及
    是否当前管理员自己的 IP。IP 维度统计全部令牌请求，包含无效令牌的 401 等状态。
    """
    data = token_guard.snapshot()
    token_ids = [
        int(row["key"]) for row in data["tokens"] if str(row["key"]).isdigit()
    ]
    rows = (
        db.query(AccessToken).filter(AccessToken.id.in_(token_ids)).all()
        if token_ids else []
    )
    by_id = {row.id: row for row in rows}
    user_ids = {row.user_id for row in rows}
    users = (
        db.query(User).filter(User.id.in_(user_ids)).all() if user_ids else []
    )
    by_user = {user.id: user for user in users}

    now = datetime.now()
    for row in data["tokens"]:
        key = str(row["key"])
        token = by_id.get(int(key)) if key.isdigit() else None
        owner = by_user.get(token.user_id) if token else None
        row["token_name"] = token.name if token else ""
        row["scope"] = (token.scope or "student") if token else ""
        row["user_no"] = owner.student_no if owner else ""
        row["user_name"] = account_name(db, owner) if owner else ""
        if token is None:
            status_name = "missing"
        elif token.revoked_at is not None:
            status_name = "revoked"
        elif token.expires_at is not None and token.expires_at <= now:
            status_name = "expired"
        else:
            status_name = "active"
        row["token_status"] = status_name
        row["token_active"] = status_name == "active"
    for row in data["ips"]:
        key = str(row["key"])
        row["banned"] = get_active_ban(db, key) is not None
        row["is_self"] = key == ip
    return data


@router.post("/rate-limits/reset", summary="清零令牌限流计数（仅管理员）")
def reset_rate_limits(
    request: Request,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
):
    """窗口本来只有 60 秒，一般用不着；留着是为了「改了上限想立刻生效」这种场合"""
    token_guard.reset()
    log_operation(
        db, user, action="清零令牌限流", detail="手动清空限流计数（不是解封）",
        ip=get_client_ip(request),
    )
    db.commit()
    return {"message": "已清零"}


@router.post("/ip-bans", summary="手动封禁 IP 或网段")
def create_ip_ban(
    payload: IpBanRequest,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """手动封禁。三步校验的顺序是有讲究的，别调换（见下面每条的理由）。"""
    # ① 格式：单个 IP 或 CIDR 网段都收，不接受带端口的写法
    normalized = normalize_target(payload.target)
    if normalized is None:
        raise HTTPException(
            status_code=400,
            detail="IP 或网段格式不正确（示例：203.0.113.9 或 203.0.113.0/24）",
        )

    # ② 不能封到操作者自己头上。用**包含**判定而不是相等判定：
    #    填 0.0.0.0/0 或 127.0.0.0/8 也会被这条挡住，顺手避免「一个网段把所有人
    #    （包括自己）一起封掉」——那种情况下连挽救的入口都没有了。
    #    这条要放在「可信网段」之前：本地开发时 peer 就是 127.0.0.1、正好落在
    #    默认可信网段里，先判可信网段会给出牛头不对马嘴的提示
    if target_matches(normalized, ip):
        raise HTTPException(status_code=400, detail="不能封禁当前操作所在的 IP")

    # ③ 不能封到反向代理网段。没有这条的话，管理员一个手滑填 172.16.0.0/12
    #    就等于把全班挡在门外，而且**连挽救的入口（登录）都一起没了**
    if _overlaps_trusted_proxies(normalized):
        raise HTTPException(
            status_code=400,
            detail="该网段与反向代理网段重叠，封禁会导致所有人无法登录",
        )

    record = ban_ip(
        db, normalized, payload.minutes, reason=payload.reason, operator=user,
    )
    if record is None:
        # 结束时间没有任何变化（重复点了同一个时长），不报错也不留痕，
        # 和冻结那套的容错口径一致
        return {"message": "该目标已在封禁中，设置未发生变化"}

    log_operation(
        db, user, "封禁IP", target=normalized,
        detail=_ban_log_detail(record, payload.reason), ip=ip,
    )
    db.commit()
    return {"message": "已封禁"}


@router.delete("/ip-bans/{ban_id}", summary="解除 IP 封禁")
def delete_ip_ban(
    ban_id: int,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """按主键解封。

    接口参数用自增 id 而不是 target：IPv6 和网段里的 / : % 在 URL 路径里
    都要转义，转完还可能被中间层还原错，踩一次很难查。前端列表里本来就有 id。

    解封后必须清掉内存里的失败计数，否则该 IP 下次输错一次立刻又被自动封，
    管理员会以为「解封没生效」。
    """
    record = unban_ip(db, ban_id)
    if record is None:
        raise HTTPException(status_code=404, detail="该封禁记录不存在，可能已被解除")

    clear_failures(record.target)
    log_operation(db, user, "解封IP", target=record.target, ip=ip)
    db.commit()
    return {"message": "已解除封禁"}


def _overlaps_trusted_proxies(target: str) -> bool:
    """这个封禁目标是否和任一可信代理网段有交集

    没配 TRUSTED_PROXIES 时无法判定，一律返回 False（放行）。
    这是**预期的降级**：那种部署下 XFF 本来就不采信，
    也就分不清谁是真的客户端，封网段的风险由「不能封自己」那条兜住。
    """
    nets = parse_cidrs(settings.trusted_proxies)
    if not nets:
        return False
    net = parse_network(target)
    if net is None:
        return False
    for trusted in nets:
        try:
            if net.overlaps(trusted):
                return True
        except (TypeError, ValueError):
            # v4 网段和 v6 网段没法比，那本来就不重叠
            continue
    return False


def _ban_log_detail(record: IpBan, reason: str) -> str:
    """拼操作日志的 detail：说清楚封到什么时候"""
    if record.expires_at is None:
        until = "永久"
    else:
        until = record.expires_at.strftime("%Y-%m-%d %H:%M")
    return f"至 {until}" + (f"；原因：{reason}" if reason else "")


# ==================== 资料下载管理 ====================
# 只有管理员能改资料清单；普通用户读的接口在 resources.py 里。


@router.get("/resources", summary="资料列表（管理员用）")
def admin_list_resources(
    _: User = Depends(admin_required),
    db: Session = Depends(get_db),
):
    """返回所有资料条目，不分组，按分类+排序。
    管理界面用，方便做拖拽排序和增删改。
    """
    rows = list_all_resources(db)
    return [
        {
            "id": r.id,
            "name": r.name,
            "file_name": r.file_name,
            "original_name": r.original_name,
            "category": r.category,
            "sort_order": r.sort_order,
            "size": 0,  # 前端暂时不用
            "download_count": r.download_count or 0,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.post("/resources", summary="上传新资料")
async def upload_resource(
    user: User = Depends(admin_required),
    name: str = Form(..., min_length=1, max_length=200, description="显示名称"),
    category: str = Form(..., min_length=1, max_length=50, description="分类名称"),
    file: UploadFile = File(..., description="资料文件"),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """上传一个新资料到指定分类

    文件存到 data/downloads/，文件名用 UUID 前缀（防路径穿越和重名覆盖）。
    """
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="文件不能为空")
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="文件不能超过 50MB")

    original = file.filename or name
    row = add_resource(db, name, category, content, original)
    log_operation(
        db, user, "上传资料", target=f"{category}/{name}",
        detail=f"文件：{original}，{len(content)} 字节",
        ip=ip,
    )
    db.commit()
    db.refresh(row)
    return {"message": "上传成功", "id": row.id}


@router.put("/resources/{resource_id}", summary="修改资料信息")
def update_resource_api(
    resource_id: int,
    user: User = Depends(admin_required),
    name: str = Form(None, max_length=200, description="新的显示名称"),
    category: str = Form(None, max_length=50, description="新的分类"),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """只改名称和/或分类，不改文件本身"""
    if name is None and category is None:
        raise HTTPException(status_code=400, detail="至少改一项")

    row = update_resource(db, resource_id, name=name, category=category)
    if not row:
        raise HTTPException(status_code=404, detail="资料不存在")

    detail_parts = []
    if name is not None:
        detail_parts.append(f"名称→{name}")
    if category is not None:
        detail_parts.append(f"分类→{category}")
    log_operation(
        db, user, "修改资料", target=f"{row.category}/{row.name}",
        detail="，".join(detail_parts),
        ip=ip,
    )
    db.commit()
    return {"message": "已更新"}


@router.put("/resources/categories/order", summary="调整资料分类的展示顺序")
def reorder_resource_categories(
    order: list[str],
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """按给定顺序显示分类（数组顺序即页面顺序）

    只影响「分类之间」的先后；分类里的资料顺序仍由 /resources/reorder/{category} 管。
    """
    reorder_categories(db, order)
    log_operation(
        db, user, "重排资料分类", target="资料下载",
        detail=f"调整 {len(order)} 个分类的顺序",
        ip=ip,
    )
    db.commit()
    return {"message": "已更新顺序"}


@router.put("/resources/reorder/{category}", summary="重排某分类下的资料顺序")
def reorder_resources(
    category: str,
    order: list[int],
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """按给定的 ID 列表重排某个分类内的资料顺序"""
    reorder_category(db, category, order)
    log_operation(
        db, user, "重排资料", target=category,
        detail=f"调整 {len(order)} 项的顺序",
        ip=ip,
    )
    db.commit()
    return {"message": "已更新顺序"}


@router.delete("/resources/{resource_id}", summary="删除资料")
def remove_resource(
    resource_id: int,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """同时删除数据库记录和磁盘文件。不可恢复。"""
    row = db.query(Resource).filter(Resource.id == resource_id).first()
    target_label = f"{row.category}/{row.name}" if row else f"id={resource_id}"

    ok = delete_resource(db, resource_id)
    if not ok:
        raise HTTPException(status_code=404, detail="资料不存在")

    log_operation(
        db, user, "删除资料", target=target_label,
        ip=ip,
    )
    db.commit()
    return {"message": "已删除"}


# ==================== 资料分享外链 ====================
# 创建在用户侧（resources.py，登录即可），管理和吊销只给管理员。


@router.get("/resource-shares", summary="资料分享外链列表（管理员）")
def admin_list_resource_shares(
    _: User = Depends(admin_required),
    db: Session = Depends(get_db),
):
    """全部资料外链：创建人、创建时间、有效期、经链接的下载次数、最近下载时间

    按创建时间倒序，新的在最上面。过期 / 已吊销的行照样返回 ——
    管理员要看的是「我分享过什么」，不是「还有哪些能用」。
    """
    return list_share_links(db)


@router.post("/resource-shares/{link_id}/revoke", summary="吊销资料分享外链")
def admin_revoke_resource_share(
    link_id: int,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """立刻让一条外链失效。已下载的文件收不回来，但链接此后打不开"""
    link = revoke_share_link(db, link_id)
    if not link:
        raise HTTPException(status_code=404, detail="外链不存在")

    resource = db.query(Resource).filter(Resource.id == link.resource_id).first()
    target = (
        f"{resource.category}/{resource.name}" if resource else f"资料 id={link.resource_id}"
    )
    log_operation(
        db, user, "吊销资料外链", target=target,
        detail=(
            f"创建人 {link.created_by_no} {link.created_by_name}；"
            f"经链接下载 {link.download_count or 0} 次"
        ),
        ip=ip,
    )
    db.commit()
    return {"message": "已吊销"}


# ==================== 文件访问日志 ====================

@router.get(
    "/file-access-logs",
    response_model=FileAccessLogListResponse,
    summary="文件访问日志（查看/下载）",
)
def list_file_access_logs(
    _: User = Depends(admin_required),
    user: str | None = Query(None, description="按访问人姓名或学号模糊搜索"),
    file: str | None = Query(None, description="按文件标题模糊搜索"),
    action: str | None = Query(None, description="按动作筛选：view / download，留空=全部"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = db.query(FileAccessLog)
    if user:
        query = query.filter(
            or_(
                FileAccessLog.user_name.like(f"%{user}%"),
                FileAccessLog.user_no.like(f"%{user}%"),
            )
        )
    if file:
        query = query.filter(FileAccessLog.file_title.like(f"%{file}%"))
    if action:
        query = query.filter(FileAccessLog.action == action)

    total = query.count()
    items = (
        query.order_by(FileAccessLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {"total": total, "items": items}


def _match_file_access_log(
    db: Session, parsed: dict, log_source: str, *, batch_prefix: str = "",
):
    """拿令牌去文件访问日志里核对，返回 (action, ip, matched)

    这是材料类水印的**验真**环节：水印是页面里的一行文本，谁都能照抄一份；
    日志是服务端写的，抄不了。核不上就说明「这份水印没有对应的下发记录」，
    可能是伪造的，也可能是别的实例签发的。

    窗口 ±5 秒：水印和日志在同一个请求里生成，差得极小；再放宽会把同一个人
    一分钟内下的另一份串进来（同一份材料连看两次是常事）。

    `batch_prefix`：整批打包只写一条「整批 N 人」的日志，包里每一份的令牌
    file_id 各不相同，按 id 核对必然落空。退一步认「同一人、同来源、标题以
    这个前缀开头」的那条。日志写在打包**开始前**，所以窗口只往前放宽
    （几十份 PDF 逐份生成，最后一份可能比日志晚十几秒）。
    """
    accessed_at = datetime.fromtimestamp(parsed["timestamp"])
    row = (
        db.query(FileAccessLog)
        .filter(
            FileAccessLog.user_no == parsed["user_no"],
            FileAccessLog.source == log_source,
            FileAccessLog.file_id == parsed["file_id"],
            FileAccessLog.created_at >= accessed_at - timedelta(seconds=5),
            FileAccessLog.created_at <= accessed_at + timedelta(seconds=5),
        )
        .order_by(FileAccessLog.id.desc())
        .first()
    )
    if row:
        return row.action, row.ip, True
    if batch_prefix:
        row = (
            db.query(FileAccessLog)
            .filter(
                FileAccessLog.user_no == parsed["user_no"],
                FileAccessLog.source == log_source,
                FileAccessLog.file_title.like(f"{batch_prefix}%"),
                FileAccessLog.created_at >= accessed_at - timedelta(minutes=10),
                FileAccessLog.created_at <= accessed_at + timedelta(seconds=5),
            )
            .order_by(FileAccessLog.id.desc())
            .first()
        )
        if row:
            return row.action, row.ip, True
    return None, None, False


def _audit_office_call(
    db: Session, user: User, action: str, detail: str = "", ip: str | None = None,
) -> None:
    """谁用过溯源/材料校验 —— 这两条链路以前一条日志都不留"""
    log_operation(db, user, action=action, detail=detail, ip=ip)


@router.post(
    "/file-access-logs/extract",
    response_model=WatermarkExtractResponse,
    summary="从 PDF 中提取不可见水印（溯源）",
)
async def extract_watermark_from_pdf(
    request: Request,
    user: User = Depends(committee_required),
    file: UploadFile = File(..., description="待提取水印的 PDF 文件"),
    db: Session = Depends(get_db),
):
    """上传一份 PDF，提取里面的不可见水印令牌，解析出下载人、时间、文件信息

    口径：系统直接发出去的裸 PDF 一律带这层水印（成品证明与依据、请假审批表与证明材料、
    通行证 / 承诺书 / 行驶证、选票与计票报告、导出文件、收集答卷附件、学生备注附件）。
    例外是本来就公开的东西：通知附件、资料下载、公开公告，以及反馈附件 —— 那些谁都
    拿得到，打水印没有溯源意义。令牌里的来源段决定 file_id 指哪张表（各表 id 都从 1
    开始，必然撞号）：ann = 公告文件、exp = 导出文件、lea = 请假审批表、lep = 请假
    证明材料、evpa = 通行证申请表、evpc = 使用承诺书、evl = 行驶证、evcp = 行驶证复印件、pvb = 选票、
    pvt = 计票报告、crt = 证明（成品与依据/范本）、col = 收集答卷附件、
    sra = 学生备注附件。
    """
    # 先记一笔「谁在什么时候上传了哪份文件来查」：不论查没查到，工具被用过这件事
    # 本身就要留痕（以前这条链路一条日志都没有）
    _audit_office_call(
        db, user, "调用水印溯源",
        detail=f"文件：{file.filename or '（无文件名）'}",
        ip=get_client_ip(request),
    )
    db.commit()

    # 校验必须是 PDF
    filename = file.filename or ""
    if not filename.lower().endswith(".pdf"):
        return {"found": False, "message": "只支持 PDF 文件"}

    content = await file.read()
    if not content:
        return {"found": False, "message": "文件为空"}

    # 限制大小，防止超大文件把内存打满
    if len(content) > 50 * 1024 * 1024:
        return {"found": False, "message": "文件过大（上限 50MB）"}

    tokens = extract_watermarks(content)
    if not tokens:
        return {"found": False, "message": "未检测到水印"}

    # 逐组验签：一份文件里可能有多组令牌（被拼接过、被两个实例各打过一次、
    # 或者只删掉了其中一处）。通过的才可能是「本实例签发过」的那一组，
    # 没通过的单独留一份，最后作为冲突提示报出来
    passed: list[tuple[str, dict]] = []
    rejected: list[tuple[str, dict, str]] = []
    for candidate in tokens:
        item = parse_watermark_token(candidate)
        if not item:
            continue
        error = verify_watermark_token(item)
        if error:
            rejected.append((candidate, item, error))
        else:
            passed.append((candidate, item))

    def _candidates() -> list[dict]:
        rows = [
            {
                "token": candidate, "verify_error": "",
                "user_no": item["user_no"], "timestamp": item["timestamp"],
                "source": item["source"], "file_id": item["file_id"],
            }
            for candidate, item in passed
        ]
        rows += [
            {
                "token": candidate, "verify_error": error,
                "user_no": item["user_no"], "timestamp": item["timestamp"],
                "source": item["source"], "file_id": item["file_id"],
            }
            for candidate, item, error in rejected
        ]
        return rows

    if not passed:
        # 一组都没验过：报第一组的原因，**不再往下查表** —— 拿不可信的编号去
        # 查本库，只会把无辜的人指出来
        token, parsed, verify_error = rejected[0]
        return {
            "found": True,
            "token": token,
            "verify_error": verify_error,
            "candidates": _candidates(),
            "message": (
                "此文件不是来自本系统"
                if verify_error.startswith("不是本实例")
                else "签名校验失败：令牌被修改"
            ),
        }

    token, parsed = passed[0]
    verify_error = ""
    # 多组都验过但内容不同 = 拼接过或重复导出；有效与无效混杂 = 有人动过手
    conflict = ""
    if len(passed) > 1:
        conflict = f"文件里有 {len(passed)} 组水印且互相矛盾，可能被拼接过或重复导出"
    if rejected:
        conflict = f"{conflict}；同时存在验证失败的水印条目" if conflict else \
            "同时存在验证失败的水印条目"

    # 试着从数据库里把人和文件的详细信息捞出来，方便管理员直接看
    user_row = db.query(User).filter(User.student_no == parsed["user_no"]).first()
    user_name = account_name(db, user_row) if user_row else None

    accessed_at = datetime.fromtimestamp(parsed["timestamp"])

    # file_id 是哪张表的主键，由令牌里的来源段决定 —— 公告、导出、请假表、电动车
    # 两张表的 id 各自从 1 编号、必然撞号，只按 id 查会互相溯错。来源段是后加的，
    # 旧令牌没有：那时只有公告会打水印，但升级前生成的导出 PDF 也长这样，
    # 所以按「先公告、查不到再导出」兜底。几张表都不能互相兜底
    from ..models import (
        Announcement,
        AttendanceRecord,
        Checkin,
        DocumentRequest,
        Collection,
        EvPassRequest,
        ExportRequest,
        LeaveRequest,
    )

    source_code = parsed["source"]
    sheet_record = None
    if source_code == TOKEN_SOURCE_ATTENDANCE_SHEET:
        sheet_record = db.get(AttendanceRecord, parsed["file_id"])
    elif source_code == TOKEN_SOURCE_CHECKIN_SHEET:
        sheet_record = db.get(Checkin, parsed["file_id"])
    file_row = None
    export_row = None
    leave_row = None
    ev_pass_row = None
    poll_row = None
    cert_row = None
    collection_row = None
    remark_student = None

    # 三处 `not in (...)` 都要把电动车两个来源一起排掉：漏一处，同号的公告 / 导出
    # 就会先被查出来，把电动车的水印溯到一份八竿子打不着的文件上
    if source_code not in (
        TOKEN_SOURCE_EXPORT, TOKEN_SOURCE_LEAVE, TOKEN_SOURCE_LEAVE_PROOF,
        TOKEN_SOURCE_EV_APPLY, TOKEN_SOURCE_EV_PROMISE, TOKEN_SOURCE_EV_LICENSE,
        TOKEN_SOURCE_EV_COPY, TOKEN_SOURCE_POLL_BALLOT, TOKEN_SOURCE_POLL_TALLY,
        TOKEN_SOURCE_CERTIFICATE, TOKEN_SOURCE_COLLECTION,
        TOKEN_SOURCE_STUDENT_REMARK, TOKEN_SOURCE_ATTENDANCE_SHEET, TOKEN_SOURCE_CHECKIN_SHEET,
    ):
        file_row = db.query(Announcement).filter(Announcement.id == parsed["file_id"]).first()
    if file_row is None and source_code not in (
        TOKEN_SOURCE_ANNOUNCEMENT, TOKEN_SOURCE_LEAVE, TOKEN_SOURCE_LEAVE_PROOF,
        TOKEN_SOURCE_EV_APPLY, TOKEN_SOURCE_EV_PROMISE, TOKEN_SOURCE_EV_LICENSE,
        TOKEN_SOURCE_EV_COPY, TOKEN_SOURCE_POLL_BALLOT, TOKEN_SOURCE_POLL_TALLY,
        TOKEN_SOURCE_CERTIFICATE, TOKEN_SOURCE_COLLECTION,
        TOKEN_SOURCE_STUDENT_REMARK, TOKEN_SOURCE_ATTENDANCE_SHEET, TOKEN_SOURCE_CHECKIN_SHEET,
    ):
        export_row = db.query(ExportRequest).filter(ExportRequest.id == parsed["file_id"]).first()
    # 请假与电动车这两支是**正面列表**（不是「排除其他来源」）：来源段是 None 的
    # 老令牌只能是公告或导出，不能落进这两支。写成 `not in (...)` 就反了 ——
    # 那会让 evpa 的令牌去查请假表，撞上一个同号的 LeaveRequest 就溯错成请假表
    if file_row is None and export_row is None and source_code in (
        None, TOKEN_SOURCE_LEAVE, TOKEN_SOURCE_LEAVE_PROOF,
    ):
        leave_row = db.query(LeaveRequest).filter(LeaveRequest.id == parsed["file_id"]).first()
    # 电动车的三份共用「同一张申请表」这个 id：系统生成的申请表/承诺书、学生传的
    # 行驶证，先合起来查一次，再按来源决定标题
    if file_row is None and export_row is None and leave_row is None and source_code in (
        TOKEN_SOURCE_EV_APPLY, TOKEN_SOURCE_EV_PROMISE, TOKEN_SOURCE_EV_LICENSE,
        TOKEN_SOURCE_EV_COPY,
    ):
        ev_pass_row = (
            db.query(EvPassRequest).filter(EvPassRequest.id == parsed["file_id"]).first()
        )
    if (
        file_row is None and export_row is None and leave_row is None
        and ev_pass_row is None
        and source_code == TOKEN_SOURCE_CERTIFICATE
    ):
        cert_row = (
            db.query(DocumentRequest)
            .filter(DocumentRequest.id == parsed["file_id"])
            .first()
        )
    if (
        file_row is None and export_row is None and leave_row is None
        and ev_pass_row is None and cert_row is None
        and source_code == TOKEN_SOURCE_COLLECTION
    ):
        collection_row = (
            db.query(Collection).filter(Collection.id == parsed["file_id"]).first()
        )
    if (
        file_row is None and export_row is None and leave_row is None
        and ev_pass_row is None and cert_row is None and collection_row is None
        and source_code == TOKEN_SOURCE_STUDENT_REMARK
    ):
        remark_student = db.query(Student).filter(Student.id == parsed["file_id"]).first()
    if (
        file_row is None and export_row is None and leave_row is None
        and ev_pass_row is None and cert_row is None and collection_row is None
        and remark_student is None
        and source_code in (TOKEN_SOURCE_POLL_BALLOT, TOKEN_SOURCE_POLL_TALLY)
    ):
        poll_row = db.query(Poll).filter(Poll.id == parsed["file_id"]).first()

    if source_code in (TOKEN_SOURCE_ATTENDANCE_SHEET, TOKEN_SOURCE_CHECKIN_SHEET):
        source_type = "attendance_sheet" if source_code == TOKEN_SOURCE_ATTENDANCE_SHEET else "checkin_sheet"
        title = getattr(sheet_record, "remark" if source_type == "attendance_sheet" else "title", "")
        file_title = (title or f"考勤 #{parsed['file_id']}") + "签到记录"
        export_type = export_scope = export_status = export_reviewer = None
        action, ip, log_matched = _match_file_access_log(db, parsed, source_type)
    elif file_row:
        source_type = "announcement"
        file_title = file_row.title

        # 拿令牌去文件访问日志里核对（动作、IP）
        # 必须锁 source：计票报告/选票的 file_id 也是 polls.id，和公告 id 撞号，
        # 不锁的话核出来的可能是某场投票那条记录
        matched = (
            db.query(FileAccessLog)
            .filter(
                FileAccessLog.user_no == parsed["user_no"],
                FileAccessLog.source == "announcement",
                FileAccessLog.file_id == parsed["file_id"],
                FileAccessLog.created_at >= accessed_at - timedelta(seconds=5),
                FileAccessLog.created_at <= accessed_at + timedelta(seconds=5),
            )
            .order_by(FileAccessLog.id.desc())
            .first()
        )
        action = matched.action if matched else None
        ip = matched.ip if matched else None
        log_matched = matched is not None

        export_type = None
        export_scope = None
        export_status = None
        export_reviewer = None

    elif export_row:
        # 导出现在也写下发行（api/exports.py 的 download_file），所以能核到
        # 「谁在什么时候下载走的」。核不上（老文件、或别的实例签发的）就只报
        # 「谁申请的、何时生成的」—— 这两件事本来就是不同的人
        source_type = "export"
        file_title = export_row.file_original_name or "导出文件"
        export_type = export_row.export_type
        export_scope = scope_label(export_row.scope_type)
        export_status = export_row.status
        export_reviewer = export_row.reviewer_name or None
        action, ip, log_matched = _match_file_access_log(db, parsed, "export")

    elif leave_row:
        # 同一张请假单上有两份 PDF：审批表（lea，系统生成）和证明材料（lep，
        # 学生上传），file_id 都是 leave_requests.id，只能靠来源段分辨。
        # 两份都写下发行，但落在不同的日志来源（leave_table / leave_proof），
        # 免得核对时把「看了证明」当成「下了审批表」
        leave_is_proof = source_code == TOKEN_SOURCE_LEAVE_PROOF
        source_type = "leave_proof" if leave_is_proof else "leave"
        what = "请假证明材料" if leave_is_proof else "请假审批表"
        file_title = f"{leave_row.student_name}的{what}（{leave_row.start_at:%Y-%m-%d}）"
        export_type = None
        export_scope = None
        export_status = None
        export_reviewer = None
        if leave_is_proof:
            action, ip, log_matched = _match_file_access_log(db, parsed, "leave_proof")
        else:
            # 整批打包只写一条「整批 N 人」，包内其余那份靠标题前缀兜回来
            action, ip, log_matched = _match_file_access_log(
                db, parsed, "leave_table", batch_prefix="请假审批表（整批",
            )

    elif ev_pass_row:
        # 电动车这几份的 file_id 都是 ev_pass_requests.id，只能靠来源段分开。
        # 申请表 / 承诺书 / 行驶证都写文件访问日志（view / download 分开），可以核对
        # 动作与 IP；行驶证复印件仍按设计不写日志，只能凭水印说清谁取的。
        # 申请表与承诺书共用 source_type="evpass"、靠标题区分（少给前端一支
        # v-else-if，反正「哪一份」从标题上一眼就看出来了），行驶证是学生传的
        # 材料、另给一支只在通用模板里显示
        ev_is_license = source_code == TOKEN_SOURCE_EV_LICENSE
        source_type = "evpass_license" if ev_is_license else "evpass"
        who = ev_pass_row.student.name if ev_pass_row.student else "（学生已删除）"
        if ev_is_license:
            what = "电动车行驶证"
        elif source_code == TOKEN_SOURCE_EV_COPY:
            what = "电动车行驶证复印件"
        elif source_code == TOKEN_SOURCE_EV_PROMISE:
            what = "电动车使用承诺书"
        else:
            what = "电动车通行证申请表"
        # 日期取申请当天（created_at），和下载下来的文件名口径一致；
        # 手工导进来的行可能没有 created_at，退回访问时间，总之别让格式化炸掉
        day = (ev_pass_row.created_at or accessed_at).strftime("%Y-%m-%d")
        file_title = f"{who}的{what}（{day}）"
        export_type = None
        export_scope = None
        export_status = None
        export_reviewer = None
        action, ip, log_matched = (None, None, False)
        if ev_is_license:
            action, ip, log_matched = _match_file_access_log(db, parsed, "evpass_license")
        elif source_code == TOKEN_SOURCE_EV_APPLY:
            action, ip, log_matched = _match_file_access_log(db, parsed, "evpass_apply")
        elif source_code == TOKEN_SOURCE_EV_PROMISE:
            action, ip, log_matched = _match_file_access_log(db, parsed, "evpass_promise")

    elif cert_row:
        # 证明这条申请下有两类 PDF：管理员上传的成品、学生传的依据/范本，
        # 都是 certificate_requests.id，溯源到「哪一单」就够了
        source_type = cert_row.kind
        who = cert_row.student.name if cert_row.student else "（学生已删除）"
        file_title = f"{who}的{'报送盖章' if cert_row.kind == 'submission' else '证明'}申请「{cert_row.title or '未命名'}」"
        export_type = None
        export_scope = None
        export_status = None
        export_reviewer = None
        action, ip, log_matched = _match_file_access_log(db, parsed, source_type)

    elif collection_row:
        # 答卷附件：file_id 指向收集本身而不是某一份答卷 —— 匿名口径下也不该
        # 从水印里反查是谁交的，能说清「哪场收集的附件」就够
        source_type = "collection"
        file_title = f"收集「{collection_row.title or '未命名'}」的附件"
        export_type = None
        export_scope = None
        export_status = None
        export_reviewer = None
        # 答卷附件不记下发日志（一场收集几十份，一次批阅就把日志刷满），
        # 只能凭令牌本身认人
        action = None
        ip = None
        log_matched = False

    elif remark_student:
        # 学生备注里的附件：file_id 是 students.id，能说清「谁的备注附件」
        source_type = "student_remark"
        file_title = f"{remark_student.name}的备注附件"
        export_type = None
        export_scope = None
        export_status = None
        export_reviewer = None
        action, ip, log_matched = _match_file_access_log(db, parsed, source_type)

    elif poll_row:
        # 选票和计票报告的 file_id 都是 polls.id，只能靠来源段分辨 ——
        # 所以计票报告用了 pvt，不能再跟选票共用 pvb
        poll_is_tally = source_code == TOKEN_SOURCE_POLL_TALLY
        source_type = "poll_tally" if poll_is_tally else "poll"
        poll_log_source = "poll_tally" if poll_is_tally else "poll_ballot"
        file_title = (
            f"投票“{poll_row.title or '未命名投票'}”的"
            f"{'计票报告' if poll_is_tally else '选票'}"
        )
        # 这两份从 3.0.12 起也写文件访问日志了，按来源 + poll id 核对动作和 IP。
        # 升级前下载的那批没有记录，核不到就是核不到，不硬凑
        matched = (
            db.query(FileAccessLog)
            .filter(
                FileAccessLog.user_no == parsed["user_no"],
                FileAccessLog.source == poll_log_source,
                FileAccessLog.file_id == parsed["file_id"],
                FileAccessLog.created_at >= accessed_at - timedelta(seconds=5),
                FileAccessLog.created_at <= accessed_at + timedelta(seconds=5),
            )
            .order_by(FileAccessLog.id.desc())
            .first()
        )
        export_type = None
        export_scope = None
        export_status = None
        export_reviewer = None
        action = matched.action if matched else None
        ip = matched.ip if matched else None
        log_matched = matched is not None

    else:
        # 都不是，就只显示 token 里的基本信息
        source_type = None
        file_title = None
        export_type = None
        export_scope = None
        export_status = None
        export_reviewer = None
        action = None
        ip = None
        log_matched = False

    # 令牌写着来源是公告，公告表里却查不到那一行 —— 这份文件已经从「文件公开」里
    # 删掉了（删除时连它的访问记录一起清，所以动作和 IP 必然也核不到，file_title
    # 还是空的）。认来源段就够了：写着 ann 时上面那三支查询都不会去查别的表，
    # 落到 else 只可能是公告查不到。老令牌没有来源段，公告和导出都查不到时分不清
    # 是哪一种，那种情形不算「已删除」，照旧报「动作未知」
    file_deleted = (file_row is None and source_code == TOKEN_SOURCE_ANNOUNCEMENT) or (source_code in (TOKEN_SOURCE_ATTENDANCE_SHEET, TOKEN_SOURCE_CHECKIN_SHEET) and sheet_record is None)

    # 材料的日志核对结果要分两种情况说清楚：
    # 核上了 = 这份水印确实是本实例下发的（日志是服务端写的，伪造不出来）；
    # 核不上有两种可能 —— 过了 180 天保留期，或者根本不是本实例签发的（伪造）。
    # 请假审批表从这一版起也写下发行了（leave_table），所以和证明材料一个口径；
    # 电动车申请表与承诺书同样写下发行（evpass_apply / evpass_promise），复印件仍按设计
    # 不写日志，照旧要说明白，否则管理员会以为「核不到=有问题」。
    MATERIAL_LOG_SOURCES = {
        "certificate", "submission", "leave_proof", "leave", "evpass_license", "student_remark", "attendance_sheet", "checkin_sheet",
    }
    if source_type in MATERIAL_LOG_SOURCES:
        message = (
            "已核对到这次下发记录，动作与 IP 与系统一致"
            if log_matched
            else "没找到对应的下发记录：可能已过 180 天保留期，也可能不是本实例签发的文件"
        )
    elif source_type == "evpass":
        if log_matched:
            message = "已核对到这次下发记录，动作与 IP 与系统一致"
        elif source_code == TOKEN_SOURCE_EV_COPY:
            message = "电动车行驶证复印件按设计不写访问日志，凭水印即可确定下载人"
        else:
            message = "没找到对应的下发记录：可能已过 180 天保留期，也可能不是本实例签发的文件"
    elif source_type == "collection":
        message = "答卷不记录日志"
    elif source_type in ("poll", "poll_tally"):
        what = "计票报告" if source_type == "poll_tally" else "选票"
        message = (
            f"已核对到{what}的下发记录"
            if log_matched
            else f"{what}的下载记录从 3.0.12 起才写入文件访问日志，这份早于该版本，核不到动作和 IP"
        )
    elif file_deleted:
        message = "该文件已被删除"
    else:
        message = "水印提取成功"

    if conflict:
        # 冲突不该被「主结论」盖住：一份被拼过的文件，光说「某人某时下载」是不完整的
        message = f"{message}；{conflict}"

    return {
        "found": True,
        "token": token,
        "file_id": parsed["file_id"],
        "user_no": parsed["user_no"],
        "user_name": user_name,
        "file_title": file_title,
        "accessed_at": accessed_at,
        "source_type": source_type,
        "export_type": export_type,
        "export_scope": export_scope,
        "export_status": export_status,
        "export_reviewer": export_reviewer,
        "action": action,
        "ip": ip,
        "log_matched": log_matched,
        "file_deleted": file_deleted,
        "candidates": _candidates(),
        "message": message,
    }


MATERIAL_LABELS = {
    KIND_LEAVE_FORM: ("请假审批表", "审批表"),
    KIND_EV_PASS_FORM: ("电动车通行证申请表", "申请表"),
    KIND_EV_PROMISE: ("电动车使用承诺书", "承诺书"),
    KIND_CERTIFICATE_RESULT: ("证明开具成品", "成品"),
    KIND_SUBMISSION_RESULT: ("报送盖章成品", "成品"),
}
_MATERIAL_STATUS_LABELS = {
    "pending": "待受理", "accepted": "已受理", "correcting": "待补正",
    "approved": "已通过", "rejected": "已驳回", "revoked": "已撤销",
}


def _resolve_material_check_code(db: Session, parsed: tuple[str, int, int, str]) -> dict:
    """解出办件成品校验码对应的记录与当前版本

    版本摘要不参与校验位（校验位认的是单据创建时间 + 码里自带的版本号），所以旧版
    校验码也能验真通过；返回里的 `outdated` 由「码里的版本 == 当前内容重算的版本」决定。
    """
    from .ev_passes import EV_PASS_DIR
    from .leaves import LEAVE_DIR

    kind, doc_id, version, _given = parsed
    if kind in ATTENDANCE_CHECK_KINDS:
        from ..services.attendance_pdf_service import resolve_sheet_code
        return resolve_sheet_code(db, parsed)
    if kind in UPLOADED_RESULT_KINDS:
        from ..services.document_result_check_service import resolve_result_check_code
        return resolve_result_check_code(db, parsed)
    if kind == KIND_LEAVE_FORM:
        record = db.query(LeaveRequest).filter(LeaveRequest.id == doc_id).first()
        error = "对应请假记录不存在"
    else:
        record = db.query(EvPassRequest).filter(EvPassRequest.id == doc_id).first()
        error = "对应电动车通行证申请不存在"
    if record is None:
        raise HTTPException(status_code=404, detail=error)
    if not check_code_matches(parsed, record.created_at):
        raise HTTPException(status_code=404, detail="校验码无效")
    student = db.query(Student).filter(Student.id == record.student_id).first()
    if student is None:
        raise HTTPException(status_code=404, detail="申请人信息不存在")

    if kind == KIND_LEAVE_FORM:
        paths = {
            "applicant_sign": sign_photo_path(student),
            "advisor_sign": (
                LEAVE_DIR / Path(record.advisor_sign_file).name
                if record.advisor_sign_file else None
            ),
            "college_sign": (
                LEAVE_DIR / Path(record.college_sign_file).name
                if record.college_sign_file else None
            ),
        }
        snapshot = leave_form_snapshot(student, record, **paths)
    elif kind == KIND_EV_PASS_FORM:
        paths = {
            "committee_sign": (
                EV_PASS_DIR / Path(record.sign_file).name if record.sign_file else None
            ),
        }
        snapshot = ev_pass_form_snapshot(student, record, **paths)
    else:
        paths = {"applicant_sign": sign_photo_path(student)}
        snapshot = ev_promise_snapshot(student, record, **paths)
    revision, current_code = material_version_and_code(
        kind, record.id, getattr(record, "created_at", None), snapshot,
    )

    return {
        "kind": kind,
        "record": record,
        "student": student,
        "paths": paths,
        "version": version,
        "current_version": revision,
        "current_code": current_code,
        "snapshot": snapshot,
    }


def _material_lookup_payload(info: dict, code: str, db: Session) -> dict:
    """办件成品校验码的查询结果（元信息、是否过时、修改摘要）"""
    kind = info["kind"]
    if kind in ATTENDANCE_CHECK_KINDS:
        from ..services.attendance_pdf_service import sheet_lookup_payload
        return sheet_lookup_payload(info, code)
    record = info["record"]
    student = info["student"]
    label, pdf_label = MATERIAL_LABELS[kind]
    outdated = info["version"] != info["current_version"]
    changes: list[str] = []
    if kind in UPLOADED_RESULT_KINDS:
        changes = info["changes"]
    elif outdated:
        old_snapshot = load_material_snapshot(db, kind, record.id, info["version"])
        changes = diff_material_snapshots(kind, old_snapshot, info["snapshot"])
    if kind in UPLOADED_RESULT_KINDS:
        title = f"{student.name}的{label}「{record.title or '未命名'}」：{info['result_name']}"
    elif kind == KIND_LEAVE_FORM:
        def day(value):
            return value.strftime("%Y-%m-%d") if value else "日期不详"
        title = (
            f"{student.name}的请假申请"
            f"（{day(record.start_at)} 至 {day(record.end_at)}）"
        )
    else:
        title = f"{student.name}的电动车申请（{record.plate_number or '未填车牌'}）"
    status = record.status
    return {
        "kind": kind,
        "label": label,
        "pdf_label": pdf_label,
        "code": code.strip().upper(),
        "current_code": info["current_code"],
        "record_id": record.id,
        "title": title,
        "applicant": {"name": student.name, "no": student.student_no},
        "status": status,
        "status_label": _MATERIAL_STATUS_LABELS.get(status, status),
        "created_at": getattr(record, "created_at", None),
        "reviewed_at": getattr(record, "reviewed_at", None),
        "outdated": outdated,
        "changes": changes,
        "pdf_available": info.get("pdf_available", True),
    }


def _resolve_check_code(
    db: Session, code: str,
) -> tuple[str, Poll, PollBallotSubmission | None, int | None, int]:
    """把码解成 (种类, 场次, 那张票, 第几张, 共几张)

    先认场次再认票：删选举是连票带报告一起硬删的，而 SQLite 的自增 id 会把
    删掉的号重新发出去 —— 删掉一场 25 张票的选举、再建一场 25 人的，新票很
    可能又拿到同一批号。所以校验位里掺了发起时刻：号撞上了，时刻撞不上，重
    算一遍就对不上，当场认定「这不是这一场」。
    """
    parsed = parse_check_code(code)
    if parsed is None:
        raise HTTPException(
            status_code=400,
            detail="校验码无效",
        )
    kind, poll_id, record_id, _given = parsed
    poll = db.query(Poll).filter(Poll.id == poll_id).first()
    if poll is not None and not check_code_matches(parsed, poll.created_at):
        # 号还在，但不是这一场：数字抄错了，或者这张纸出自一场已被删除、
        # 号被后来的场次顶掉的选举。两种都不能拿现在的记录糊弄，但也不必
        # 向前台解释是哪一种 —— 无论哪种，结论都是这串码不作数
        raise HTTPException(status_code=404, detail="校验码无效")

    if kind == "tally":
        if poll is None:
            # 这一场被删掉了：报告存档也跟着删了，没有可核的原件。
            # 这一种单独说清楚 —— 它不是「抄错了」，而是纸的出处已经没了
            raise HTTPException(status_code=404, detail="本场选举已被删除")
        if poll.mode != "ballot":
            raise HTTPException(status_code=404, detail="校验码无效")
        if poll.tally_report_at is None:
            raise HTTPException(status_code=404, detail="校验码无效")
        return kind, poll, None, None, 0

    submission = (
        db.query(PollBallotSubmission)
        .filter(
            PollBallotSubmission.id == record_id,
            PollBallotSubmission.poll_id == poll_id,
        )
        .first()
    )
    if submission is None:
        if poll is None:
            raise HTTPException(status_code=404, detail="本场选举已被删除")
        # 场次还在、票没了：可能号抄错了，也可能这张票被删了，不细分 ——
        # 结论都是这串码不作数
        raise HTTPException(status_code=404, detail="校验码无效")
    # 第几张/共几张要按导出时同一套顺序重算，否则章上的数字对不上纸
    ordered = sorted(
        db.query(PollBallotSubmission)
        .filter(PollBallotSubmission.poll_id == poll.id)
        .all(),
        key=lambda row: (row.submitted_at or datetime.min, row.id),
    )
    index = next(
        (no for no, row in enumerate(ordered, 1) if row.id == submission.id), None,
    )
    return kind, poll, submission, index, len(ordered)


@router.get(
    "/code-lookup",
    summary="按校验码调出材料应有的样子（仅管理员）",
)
def lookup_by_check_code(
    request: Request,
    code: str = Query(..., description="材料上的校验码（票面章／报告落款／办件成品页脚）"),
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """输码查记录：这串码指向的那份材料，本来应该长什么样

    纸质件没法重算摘要，只能反过来查库 —— 拿着手里的纸对着屏幕上的记录逐项
    核：名称、当事人、勾选、章上几个数、日期都对得上，就说明纸上的字没人动过。
    办件成品（请假审批表 / 电动车申请表 / 承诺书）补过签字或意见后，旧码也认可，
    返回里 outdated 标出它是否已不是当前版本，changes 是相对当前版本的改动摘要。
    证明开具、报送盖章的上传 PDF 成品按文件分别核对，仅管理员可查询；已移除的文件
    仍可查询原记录并提示缺失，不会转而显示同一申请中的另一份成品。
    点名与签到的签字记录同样仅管理员可核对，状态、签字图、成员或纸面日期变化后生成新版本。

    只给元信息，「应有的样子」另外走 `/code-lookup/pdf`。

    **返回里的 label / pdf_label 是给界面直接显示的名字**（「选票」「计票报告」，
    「票面」「报告」）。前端不按 kind 写死文案：以后新增一种印了校验码的材料，
    在这里给上这两个词就行，页面不用改。
    """
    _audit_office_call(
        db, user, "调用材料校验",
        detail=f"校验码：{code.strip().upper()}", ip=get_client_ip(request),
    )
    db.commit()

    parsed = parse_check_code(code)
    if parsed is None:
        raise HTTPException(status_code=400, detail="校验码无效")
    if parsed[0] in MATERIAL_CHECK_KINDS:
        if parsed[0] in ADMIN_MATERIAL_CHECK_KINDS and not is_admin(user):
            raise HTTPException(status_code=403, detail="仅管理员可核对该材料")
        return _material_lookup_payload(_resolve_material_check_code(db, parsed), code, db)

    kind, poll, submission, index, total = _resolve_check_code(db, code)

    if kind == "tally":
        return {
            "kind": "tally",
            # 界面直接显示的名字，别让前端按 kind 写死
            "label": "计票报告",
            "pdf_label": "报告",
            "code": code.strip().upper(),
            "poll_id": poll.id,
            "title": poll.title,
            "generated_at": poll.tally_report_at,
            # 签署人显示姓名：老数据把学号写进了这一列，页面上一串数字不像人名
            "generated_by": signer_name(db, poll.tally_report_by),
            "has_archive": tally_report_path(poll.id).exists(),
        }

    names = {row.id: row.name for row in ballot_candidates(db, poll.id)}
    marks = (
        db.query(PollBallotMark)
        .filter(PollBallotMark.submission_id == submission.id)
        .all()
    )
    return {
        "kind": "ballot",
        "label": "选票",
        "pdf_label": "票面",
        "code": code.strip().upper(),
        "poll_id": poll.id,
        "title": poll.title,
        "anonymous": bool(poll.anonymous),
        "submitted_at": submission.submitted_at,
        "index": index,
        "total": total,
        "valid": submission.is_valid is not False,
        # 不记名场次连姓名都不给：码能查到的是记录，不该顺手把「谁投的」
        # 也泄出去，那正是匿名投票要挡住的东西
        "owner": None if poll.anonymous else {
            "name": submission.student_name or "",
            "no": submission.student_no or "",
        },
        "marks": [
            {
                "name": row.candidate_name or names.get(row.candidate_id, "（另选他人）"),
                "mark": row.mark,
            }
            for row in marks
        ],
    }


@router.get(
    "/code-lookup/pdf",
    summary="按校验码取「应有材料」（仅管理员）",
)
def lookup_by_check_code_pdf(
    request: Request,
    code: str = Query(..., description="材料上的校验码（票面章／报告落款／办件成品页脚）"),
    user: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """把码指向的那张票／那份报告／那份办件成品拿出来，和手里的纸逐项对

    选票是按数据库记录重排的一份：勾选、章上四数、票名、日期与原件一致，
    但**不印「导出自…导出时间」那行** —— 那是当时导出人的信息，纸上有、
    重排的副本里没有，印上反而让人以为哪里不对。
    计票报告直接给存档原件（每场只生成一次、生成即落盘），逐字一致。
    办件成品按当前库里的签字、意见生成当前版本（旧码查到的也是当前版本，带当前码）；
    已撤销的仍会生成，但页面中央盖一枚可见的「已撤销」标记，避免被当成现行材料。
    """
    _audit_office_call(
        db, user, "调用材料校验",
        detail=f"校验码：{code.strip().upper()}", ip=get_client_ip(request),
    )
    db.commit()

    parsed = parse_check_code(code)
    if parsed is None:
        raise HTTPException(status_code=400, detail="校验码无效")
    if parsed[0] in MATERIAL_CHECK_KINDS:
        if parsed[0] in ADMIN_MATERIAL_CHECK_KINDS and not is_admin(user):
            raise HTTPException(status_code=403, detail="仅管理员可核对该材料")
        info = _resolve_material_check_code(db, parsed)
        if parsed[0] in ATTENDANCE_CHECK_KINDS:
            from ..services.attendance_pdf_service import sheet_response
            return sheet_response(db, parsed[0], info["record"].id, user, ip=get_client_ip(request))
        record = info["record"]
        if record.status not in ("approved", "revoked"):
            raise HTTPException(status_code=400, detail="该申请当前不在已通过状态，无法生成应有材料")
        student, kind, paths = info["student"], info["kind"], info["paths"]
        if kind in UPLOADED_RESULT_KINDS:
            if not info["pdf_available"]:
                raise HTTPException(status_code=404, detail="该份成品已移除或文件缺失")
            from ..services.document_result_check_service import checked_result_pdf
            content = checked_result_pdf(db, record, paths["item"], paths["result_path"])
        elif kind == KIND_LEAVE_FORM:
            content = build_leave_form_pdf(student, record, db=db, **paths)
        elif kind == KIND_EV_PASS_FORM:
            content = build_ev_pass_form_pdf(student, record, db=db, **paths)
        else:
            content = build_ev_promise_pdf(student, record, db=db, **paths)
        if record.status == "revoked":
            content = mark_pdf_revoked(content)
        db.commit()
        return Response(
            content=content,
            media_type="application/pdf",
            headers={
                "Content-Disposition": "inline; filename*=utf-8''check-copy.pdf",
                "Content-Length": str(len(content)),
                "Cache-Control": "no-store",
            },
        )

    kind, poll, submission, index, total = _resolve_check_code(db, code)

    if kind == "tally":
        path = tally_report_path(poll.id)
        if not path.exists():
            raise HTTPException(
                status_code=404, detail="这一场的报告存档已不在，调不出原件",
            )
        content = path.read_bytes()
    else:
        config = ballot_config(db, poll.id)
        candidates = ballot_candidates(db, poll.id)
        if config is None or not candidates:
            raise HTTPException(status_code=404, detail="这一场的选票配置已不在，重排不了")
        content = generate_ballot_pdf(
            poll, config, candidates, submission,
            index=index or 1, total=total or 1,
            show_footer=False,
            watermark_token=None,
        )

    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": "inline; filename*=utf-8''check-copy.pdf",
            "Content-Length": str(len(content)),
            # 核验副本不写访问日志、不改数据：管理员拿着一张纸回来验真，
            # 不该在谁的名下留一条「下载」记录
            "Cache-Control": "no-store",
        },
    )


@router.get(
    "/data-health",
    response_model=DataHealthResponse,
    summary="学生数据体检（仅管理员）",
)
def get_data_health(_: User = Depends(admin_required), db: Session = Depends(get_db)):
    """把学生表里的脏数据逐项查出来（只报告，不改数据）

    每次都全表扫一遍，不缓存也不落库：一个班几十人，查询本身就是毫秒级，
    而「上次体检是什么时候」这种状态一旦存下来就得考虑失效。
    """
    return data_health(db)


@router.post(
    "/data-health/orphans/cleanup",
    response_model=OrphanCleanupResponse,
    summary="清理孤儿文件（仅管理员）",
)
def cleanup_orphan_files(
    payload: OrphanCleanupRequest,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """删掉「磁盘上有、数据库没有任何记录指向」的文件

    **只删文件，不删数据库记录**：这些文件没有任何记录引用，删掉不会让任何页面
    变成 404。反过来、「登记了但文件丢失」只报告、不尝试修复 —— 该补哪一份
    得由人决定。删除前会重新算一遍引用，1 小时内新写的文件一律不动。
    """
    result = cleanup_orphans(db, payload.domains)
    log_operation(
        db, user, "清理孤儿文件", target="文件体检",
        detail=(
            f"删除 {result['deleted']} 个文件，释放 {human_size(result['freed_bytes'])}"
            + (f"，{result['failed']} 个删除失败" if result["failed"] else "")
            + (f"，{len(result['skipped_domains'])} 个目录因引用异常跳过" if result["skipped_domains"] else "")
        ),
        ip=ip,
    )
    db.commit()
    return {"message": "已清理", **result}


@router.get(
    "/about",
    response_model=AboutAdminResponse,
    summary="「关于班级」页的配置（仅管理员）",
)
def read_about_settings(_: User = Depends(admin_required), db: Session = Depends(get_db)):
    """班级简介、任职表开关与顺序

    members 已经按保存的顺序排好：前端照着这个顺序显示，用上下箭头调整完
    把整串学号交回来就行，不需要它自己再排一次。
    """
    cfg = about_settings(db)
    members = committee_members(db, parse_about_order(cfg.roster_order))
    return AboutAdminResponse(
        intro_enabled=bool(cfg.intro_enabled),
        intro_markdown=cfg.intro_markdown or "",
        roster_enabled=bool(cfg.roster_enabled),
        order=parse_about_order(cfg.roster_order),
        members=[
            AboutMember(student_no=m.student_no, name=m.name, position=m.class_position)
            for m in members
        ],
    )


@router.put("/about", summary="保存「关于班级」页的配置（仅管理员）")
def save_about_settings(
    data: AboutSettingsUpdate,
    _: User = Depends(admin_required),
    db: Session = Depends(get_db),
):
    put_about_settings(db, data)
    return {"message": "已保存"}


@router.get(
    "/weather-banner",
    response_model=WeatherBannerResponse,
    summary="首页天气横幅配置（仅管理员）",
)
def read_weather_banner(_: User = Depends(admin_required), db: Session = Depends(get_db)):
    """广播横幅：和「个人天气提醒」共用同一套判断，只是受众是所有人

    preview_active / preview_lines 是按**当前**预报算出来的结果 ——
    管理员改完保存就能知道「今天到底会不会冒出来」，不用等明天早上。
    """
    row = weather_notify_service.get_banner(db)
    state = weather_notify_service.banner_state(db, weather_service.forecast(db))
    return WeatherBannerResponse(
        name=row.name or "",
        lat=row.lat,
        lng=row.lng,
        site_url=row.site_url or "",
        notify_interval_minutes=weather_notify_service.interval_minutes(db),
        source=weather_service.source_of(db),
        source_label=weather_service.source_label(db),
        qweather_key=(row.qweather_key or "").strip(),
        qweather_key_set=bool((row.qweather_key or "").strip()),
        qweather_host=(row.qweather_host or "").strip(),
        enabled=bool(row.enabled),
        conditions=weather_notify_service.parse_conditions(row.conditions),
        rain_threshold=row.rain_threshold,
        heat_threshold=row.heat_threshold,
        cold_threshold=row.cold_threshold,
        wind_threshold=row.wind_threshold,
        window=row.window,
        quiet_start=row.quiet_start,
        quiet_end=row.quiet_end,
        available_conditions=[
            {"code": code, "label": label}
            for code, label in weather_notify_service.CONDITIONS.items()
        ],
        windows=[
            {"code": code, "label": label}
            for code, label in weather_notify_service.WINDOWS.items()
        ],
        preview_active=bool(state.get("active")),
        preview_lines=list(state.get("lines") or []),
    )


@router.put("/weather-banner", summary="保存首页天气横幅配置（仅管理员）")
def save_weather_banner(
    data: WeatherBannerSettingsUpdate,
    _: User = Depends(admin_required),
    db: Session = Depends(get_db),
):
    # 地点坐标：要么都给、要么都空；只填一个会让天气卡处于「配错了」状态
    if (data.lat is None) != (data.lng is None):
        raise HTTPException(status_code=400, detail="经纬度要一起填，只填一个不算有效坐标")
    if data.lat is not None and not (
        -90 <= data.lat <= 90 and -180 <= data.lng <= 180
    ):
        raise HTTPException(status_code=400, detail="经纬度超出合法范围")
    # 留空 = 天气卡不可点；填了就必须是能直接打开的 http(s) 地址
    if data.site_url and not data.site_url.strip().startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="天气网站要以 http:// 或 https:// 开头")
    if not 1 <= data.notify_interval_minutes <= 1440:
        raise HTTPException(status_code=400, detail="巡检间隔要在 1–1440 分钟之间")

    # 数据源：只认这两档；选了和风就必须有 Key —— 和 turnstile 那条口径一样，
    # 不搞「选了你但静默退回 Open-Meteo」，否则管理员会以为官方预警开着
    if data.source not in weather_service.SOURCE_LABELS:
        raise HTTPException(status_code=400, detail="数据源只能是 open_meteo 或 qweather")
    if data.source == weather_service.SOURCE_QWEATHER:
        if not (data.qweather_key or "").strip():
            raise HTTPException(
                status_code=400,
                detail="选了和风天气就必须填 API Key（它没有免费无 Key 的通道）",
            )
    # Host 允许直接粘控制台给的完整地址，去掉协议和末尾斜杠再存
    data.qweather_host = (
        (data.qweather_host or "").strip()
        .removeprefix("https://").removeprefix("http://").rstrip("/")
    )

    weather_notify_service.put_banner(db, data)
    # 地点可能刚改过：丢掉按旧坐标缓存的预报，下一轮/下一次打开首页立即按新地点取
    weather_service.reset_cache()
    state = weather_notify_service.banner_state(db, weather_service.forecast(db))
    return {
        "message": "已保存",
        "preview_active": bool(state.get("active")),
        "preview_lines": list(state.get("lines") or []),
    }


# ==================== 运维 ====================
# 运行时可改的配置（存 runtime_settings）+ 检查更新。都只有管理员能碰。


@router.get("/ops/config", summary="运行时配置（仅管理员）", response_model=OpsConfigResponse)
def read_ops_config(
    _: User = Depends(admin_required),
    db: Session = Depends(get_db),
):
    """当前所有运行时配置：分组、生效值、值是从哪来的（库 / 环境变量 / 默认）

    顺带把库里的值同步进本进程 —— 多个实例部署时，管理员打开这一页就能让
    当前实例立刻用上别处保存的配置（平时由中间件每分钟自己回查一次）。
    """
    runtime_config.load(db)
    return runtime_config.snapshot(db)


@router.put("/ops/config", summary="保存运行时配置（仅管理员）", response_model=OpsConfigSaved)
def save_ops_config(
    payload: OpsConfigUpdate,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """只改传上来的项；空串表示清除覆盖、回落到环境变量

    校验不通过时整批不落库（先校验再写），避免一半生效一半没生效。
    """
    try:
        changed = runtime_config.save(
            db,
            payload.values,
            updated_by_no=user.student_no,
            updated_by_name=account_name(db, user),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    labels = [
        runtime_config.FIELD_BY_KEY[key].label
        for key in changed
        if key in runtime_config.FIELD_BY_KEY
    ]
    log_operation(
        db, user, "修改运维配置", target="系统配置",
        detail="、".join(labels) if labels else "没有实际变化",
        ip=ip,
    )
    db.commit()
    return {"message": "已保存", "changed": changed}


# ---------- 消息通知设置（仅管理员） ----------
# 「运行维护 → 消息通知」页签的数据来源。配置本身仍存 runtime_settings，
# 这样多实例刷新、来源显示和保存后的热生效都复用 runtime_config 那一套。


@router.get(
    "/notify-settings",
    summary="消息通知全局设置与统计（仅管理员）",
    response_model=NotifySettingsResponse,
)
def read_notify_settings(
    _: User = Depends(admin_required),
    db: Session = Depends(get_db),
):
    runtime_config.load(db)
    return notify_admin_service.get_settings(db)


@router.put(
    "/notify-settings",
    summary="保存消息通知全局设置（仅管理员）",
    response_model=NotifySettingsResponse,
)
def save_notify_settings(
    payload: NotifySettingsUpdate,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    try:
        changed = notify_admin_service.save_settings(
            db, payload,
            updated_by_no=user.student_no,
            updated_by_name=account_name(db, user),
        )
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))

    labels = [
        runtime_config.FIELD_BY_KEY[key].label
        for key in changed
        if key in runtime_config.FIELD_BY_KEY
    ]
    log_operation(
        db, user, "修改消息通知设置", target="系统配置",
        detail="、".join(labels) if labels else "没有实际变化",
        ip=ip,
    )
    db.commit()
    return notify_admin_service.get_settings(db)


@router.post(
    "/notify-settings/email/force",
    summary="强制开启或关闭所有人的邮件通知（仅管理员）",
    response_model=NotifyActionResponse,
)
def force_email_notify(
    data: EmailForceRequest,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    affected = notify_admin_service.force_email(db, data.enabled)
    action = "强制开启所有人的邮件通知" if data.enabled else "强制关闭所有人的邮件通知"
    log_operation(
        db, user, action, target="全部账号",
        detail=f"影响 {affected} 个账号", ip=ip,
    )
    db.commit()
    text = "已强制开启所有人的邮件通知" if data.enabled else "已强制关闭所有人的邮件通知"
    return {"message": f"{text}（{affected} 个账号）", "affected": affected, "users": affected}


@router.post(
    "/notify-settings/weather/force",
    summary="强制开启或关闭所有人的天气提醒（仅管理员）",
    response_model=NotifyActionResponse,
)
def force_weather_notify(
    data: WeatherForceRequest,
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    if data.enabled:
        try:
            affected = notify_admin_service.force_weather_enable(db, data)
        except ValueError as exc:
            db.rollback()
            raise HTTPException(status_code=400, detail=str(exc))
        action = "强制开启所有人的天气提醒"
        detail = f"按指定配置开启 {affected} 个账号（已开启账号的配置不覆盖）"
        message = f"已按指定配置开启 {affected} 个账号的天气提醒（已开启的账号不受影响）"
    else:
        affected = notify_admin_service.force_weather_disable(db)
        action = "强制关闭所有人的天气提醒"
        detail = f"关闭 {affected} 个账号的天气提醒"
        message = f"已关闭所有人的天气提醒（{affected} 个账号）"
    log_operation(db, user, action, target="全部账号", detail=detail, ip=ip)
    db.commit()
    return {"message": message, "affected": affected, "users": affected}


@router.post(
    "/notify-settings/webpush/revoke-all",
    summary="吊销全部浏览器通知订阅（仅管理员）",
    response_model=NotifyActionResponse,
)
def revoke_all_webpush(
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    deleted, users = notify_admin_service.revoke_all_webpush(db)
    log_operation(
        db, user, "吊销全部浏览器通知订阅", target="全部账号",
        detail=f"删除 {deleted} 条订阅，涉及 {users} 个账号", ip=ip,
    )
    db.commit()
    return {
        "message": f"已吊销全部浏览器通知订阅（{deleted} 条订阅，涉及 {users} 个账号）",
        "affected": deleted,
        "users": users,
    }


@router.get(
    "/update-check",
    summary="检查是否有新版本（仅管理员）",
    response_model=UpdateCheckResponse,
)
def check_update(_: User = Depends(admin_required)):
    """问一次 GitHub Releases，结果缓存 6 小时（失败缓存 10 分钟）

    查不到时**不报错**：返回 error=unreachable，页面说一句「暂时查不到」即可。
    这里也不写操作日志 —— 只读操作不进日志（见 log_service 的说明）。
    """
    return update_service.check()
