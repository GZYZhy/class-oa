"""班级云盘的 OA 身份桥接。"""
import base64
import binascii
import hashlib
import json
import os
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi import Request as ApiRequest
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..config import BASE_DIR, login_ban_values, master_password_allowed_from, settings
from ..database import SessionLocal, get_db
from ..models import (
    AccessToken,
    AccountEvent,
    PersonalPushBatch,
    RuntimeSetting,
    Student,
    User,
)
from ..schemas import PersonalPushCreated, PersonalPushRecord
from ..services import (
    ban_ip,
    clear_failures,
    dav_guard,
    get_active_ban,
    is_ban_candidate,
    record_failure,
    runtime_config,
)
from ..services.log_service import display_name, log_operation
from ..services.notify_service import notify, recipients
from ..utils.attachments import MAX_ATTACHMENT_BYTES
from ..utils.media_type import guess_media_type
from ..utils.security import hash_token, verify_master_password
from .deps import (
    admin_required,
    get_client_ip,
    get_current_user,
    is_admin,
    is_committee,
)

router = APIRouter(prefix='/api/space', tags=['班级云盘'])
ENABLED_KEY = 'work_archive_enabled'
SYNC_OK_KEY = 'work_archive_sync_ok'
MB = 1024 * 1024
GB = 1024 * MB
LEAGUE_STATUS = '共青团员'
SHARED_SPACES = ('公共空间', '工作空间', '支部空间', '管理空间', '公告空间')
ARCHIVE_GROUPS = (
    'oa-member', 'oa-class', 'oa-committee', 'students-only',
    'oa-league', 'archive-admin',
)
DEFAULT_LIMITS = {
    'personal_student': 200 * MB,
    'personal_committee': GB,
    'public': 10 * GB,
    'work': 10 * GB,
    'league': 10 * GB,
    'management': 10 * GB,
    'announcement': 10 * GB,
}
LIMIT_KEYS = {
    key: f'work_archive_quota_{key}_bytes' for key in DEFAULT_LIMITS
}
SHARED_LIMIT_KEYS = {
    '公共空间': 'public',
    '工作空间': 'work',
    '支部空间': 'league',
    '管理空间': 'management',
    '公告空间': 'announcement',
}
SHARED_DESCRIPTIONS = {
    '公共空间': '权限：全体账号可读写。',
    '工作空间': '权限：班委及以上（含域外）可读写；普通学生不可访问。',
    '支部空间': '权限：全体共青团员可读写；其他账号不可访问。',
    '管理空间': '权限：仅管理员（含域外）可读写；其他账号不可访问。',
    '公告空间': '权限：普通账号只读；班委及以上可读写。',
}
READ_PERMISSIONS = {
    'view': True, 'download': True, 'create': False, 'modify': False,
    'delete': False, 'configured': True,
}
WRITE_PERMISSIONS = {
    'view': True, 'download': True, 'create': True, 'modify': True,
    'delete': True, 'configured': True,
}


def archive_enabled(db) -> bool:
    """运行时开关，默认开启；只在运行维护中显式关闭时停用。"""
    row = db.get(RuntimeSetting, ENABLED_KEY)
    if row is None:
        return True
    return (row.value or '').strip().lower() not in ('0', 'false', 'off', 'no')


def archive_sync_ok(db) -> bool:
    """最近一次完整账号同步是否成功；失败时拒绝云盘授权，直到重新同步成功。"""
    row = db.get(RuntimeSetting, SYNC_OK_KEY)
    return row is not None and row.value == '1'


def _archive_flags(db) -> tuple[bool, bool]:
    """一次查出云盘总开关和同步状态，给高频的 DAV 身份校验少跑一条查询。"""
    rows = {
        row.key: row.value or ''
        for row in db.query(RuntimeSetting).filter(
            RuntimeSetting.key.in_((ENABLED_KEY, SYNC_OK_KEY))
        ).all()
    }
    raw_enabled = rows.get(ENABLED_KEY)
    enabled = (
        True if raw_enabled is None
        else raw_enabled.strip().lower() not in ('0', 'false', 'off', 'no')
    )
    return enabled, rows.get(SYNC_OK_KEY) == '1'


def _save_sync_state(db, ok: bool) -> None:
    """单独落盘同步状态，不和同步过程中的其它数据库事务混在一起。"""
    db.rollback()
    db.merge(RuntimeSetting(key=SYNC_OK_KEY, value='1' if ok else '0'))
    db.commit()


def _is_archive_admin(user: User) -> bool:
    allowed = {value.strip() for value in os.getenv('OA_SPACE_ADMIN_IDS', '').split(',')}
    allowed.discard('')
    return is_admin(user) and (not allowed or str(user.id) in allowed)


def _is_league_member(db, user: User) -> bool:
    """团员身份取学生档案；域外账号没有学生档案，不属于团员空间。"""
    if user.is_external:
        return False
    return db.query(Student.political_status).filter(
        Student.student_no == user.student_no,
    ).scalar() == LEAGUE_STATUS


def _archive_username(user: User) -> str:
    """把 OA 登录名无歧义地映射为 Quantum 用户名。"""
    username = quote(user.student_no, safe='').replace('..', '%2E%2E')
    # 旧实现把 anonymous 的任意大小写和字面量 oa-anonymous 都映射到
    # oa-anonymous。用首字节的百分号形式另开命名空间，既与普通编码结果
    # 不可能冲突，也避免旧目录自动归到其中某个同名账号名下。
    if username.lower() in ('anonymous', 'oa-anonymous'):
        return f'%{ord(username[0]):02X}' + username[1:]
    return username


def _sync_secret() -> str:
    """优先读取部署时生成的密钥文件，兼容旧的直接环境变量配置。"""
    secret_file = os.getenv('OA_SPACE_SYNC_SECRET_FILE', '').strip()
    if secret_file:
        try:
            with open(secret_file, encoding='utf-8') as fh:
                secret = fh.read().strip()
        except OSError as exc:
            raise RuntimeError('无法读取班级云盘同步密钥') from exc
        if secret:
            return secret
        raise RuntimeError('班级云盘同步密钥为空')
    return os.getenv('OA_SPACE_SYNC_SECRET', '').strip()


def _groups(user: User, league_member: bool = False) -> list[str]:
    groups = ['oa-member']
    if not user.is_external:
        groups.append('oa-class')
        if (user.role or 'student') == 'student':
            groups.append('students-only')
    if is_committee(user):
        groups.append('oa-committee')
    if league_member:
        groups.append('oa-league')
    if _is_archive_admin(user):
        groups.append('archive-admin')
    return groups


def _limits(db) -> dict[str, int]:
    rows = {
        row.key: row.value
        for row in db.query(RuntimeSetting).filter(RuntimeSetting.key.in_(LIMIT_KEYS.values())).all()
    }
    result = dict(DEFAULT_LIMITS)
    for key, setting_key in LIMIT_KEYS.items():
        try:
            if rows.get(setting_key) is not None:
                result[key] = int(rows[setting_key])
        except (TypeError, ValueError):
            pass
    return result


def _quota_for(existing: dict | None, limit: int) -> dict:
    quota = {'limitBytes': limit, 'meter': 'index_scope'}
    if existing and existing.get('id'):
        quota['id'] = existing['id']
    return quota


def _desired_scopes(
    user: User, limits: dict[str, int], existing: list[dict] | None = None,
    *, league_member: bool = False,
) -> list[dict]:
    username = _archive_username(user)
    existing_by_key = {
        (scope.get('name'), scope.get('scope')): scope for scope in existing or []
    }
    personal_limit = limits['personal_committee' if is_committee(user) else 'personal_student']
    scopes = [{
        'name': '个人空间', 'scope': '/' + username,
        'permissions': dict(WRITE_PERMISSIONS),
        'quota': _quota_for(
            existing_by_key.get(('个人空间', '/' + username), {}).get('quota'),
            personal_limit,
        ),
    }]
    def shared(name: str, writable: bool = True):
        return {
            'name': name, 'scope': '/',
            'permissions': dict(WRITE_PERMISSIONS if writable else READ_PERMISSIONS),
            'quota': _quota_for(
                existing_by_key.get((name, '/'), {}).get('quota'),
                limits[SHARED_LIMIT_KEYS[name]],
            ),
        }

    scopes.append(shared('公共空间'))
    if is_committee(user) or is_admin(user):
        scopes.append(shared('工作空间'))
    if league_member or is_admin(user):
        scopes.append(shared('支部空间'))
    if is_admin(user):
        scopes.append(shared('管理空间'))
    scopes.append(shared('公告空间', writable=is_committee(user) or is_admin(user)))
    return scopes


def _sync_call(
    path: str, *, sync_user: str, method='GET', body=None, content: bytes | None = None,
    allow_conflict=False, bootstrap=False,
):
    secret = _sync_secret()
    if not secret:
        raise RuntimeError('未配置班级云盘同步密钥')
    base = os.getenv('OA_SPACE_GATEWAY', 'http://127.0.0.1:5188').rstrip('/')
    data = content if content is not None else (
        None if body is None else json.dumps(body).encode()
    )
    request = Request(
        base + ('/space/_bootstrap' if bootstrap else '/space/_sync') + path,
        data=data, method=method,
        headers={
            'X-OA-Archive-Sync': secret,
            'X-OA-Archive-User': sync_user,
            'Content-Type': 'text/plain; charset=utf-8' if content is not None else 'application/json',
        },
    )
    try:
        with urlopen(request, timeout=3) as response:
            raw = response.read()
            return json.loads(raw) if raw else None
    except HTTPError as exc:
        if allow_conflict and exc.code in (404, 409):
            return None
        raise RuntimeError(f'存档账号同步请求失败：{exc.code}') from exc


def _ensure_shared_quotas(limits: dict[str, int], sync_user: str) -> None:
    for source in SHARED_SPACES:
        limit = limits[SHARED_LIMIT_KEYS[source]]
        rows = _sync_call(
            '/api/quotas?' + urlencode({'source': source}),
            sync_user=sync_user,
            allow_conflict=True,
        ) or []
        existing = next((row for row in rows if row.get('path') in ('/', '')), None)
        payload = {
            'source': source, 'path': '/', 'limitBytes': limit,
            'meter': 'index_scope',
        }
        if existing is None:
            _sync_call(
                '/api/quotas', sync_user=sync_user, method='POST', body=payload,
            )
        elif (
            existing.get('limitBytes') != limit
            or existing.get('meter') != 'index_scope'
        ):
            _sync_call(
                '/api/quotas?' + urlencode({'source': source, 'path': '/'}),
                sync_user=sync_user, method='PATCH', body=payload,
            )


def _user_call(
    username: str, groups: list[str], path: str, *,
    method='GET', body=None, content: bytes | None = None, allow_conflict=False,
):
    secret = _sync_secret()
    if not secret:
        raise RuntimeError('未配置班级云盘同步密钥')
    base = os.getenv('OA_SPACE_GATEWAY', 'http://127.0.0.1:5188').rstrip('/')
    raw = content if content is not None else (
        None if body is None else json.dumps(body).encode()
    )
    request = Request(
        base + '/space/_user' + path, data=raw, method=method,
        headers={
            'X-OA-Archive-Sync': secret,
            'X-OA-Archive-User': username,
            'X-OA-Archive-Groups': ','.join(groups),
            'Content-Type': 'text/plain; charset=utf-8' if content is not None else 'application/json',
        },
    )
    try:
        with urlopen(request, timeout=3) as response:
            content = response.read()
            return json.loads(content) if content else None
    except HTTPError as exc:
        if allow_conflict and exc.code in (404, 409):
            return None
        raise RuntimeError(f'存档文件初始化失败：{exc.code}') from exc


def _ensure_space_descriptions(desired: dict[str, User], sync_user: str) -> None:
    for source, permission_text in SHARED_DESCRIPTIONS.items():
        content = f'{source}\n{permission_text}\n'.encode()
        _sync_call(
            '/api/resources?' + urlencode({
                'source': source, 'path': '/权限说明.txt',
            }),
            sync_user=sync_user, method='POST', content=content, allow_conflict=True,
        )
    for username, (user, league_member) in desired.items():
        content = f'个人空间\n权限：仅账号 {user.student_no} 本人可读写。\n'.encode()
        _user_call(
            username, _groups(user, league_member),
            '/api/resources?' + urlencode({
                'source': '个人空间', 'path': '/权限说明.txt',
            }),
            method='POST', content=content, allow_conflict=True,
        )


def _destroy_personal_space(username: str, sync_user: str) -> None:
    """销毁待删除账号在个人空间里的整个目录，失败时保留账号等待下次重试。"""
    _user_call(
        sync_user, ['oa-member', 'archive-admin'],
        '/api/resources?' + urlencode({
            'source': '个人空间', 'path': '/' + username,
        }),
        method='DELETE', allow_conflict=True,
    )


def reconcile_archive_accounts() -> bool:
    """对齐 Quantum 账号、角色、空间授权和配额；异常不阻塞 OA。"""
    db = SessionLocal()
    try:
        if not archive_enabled(db):
            return False
        if not _sync_secret():
            _save_sync_state(db, False)
            return False
        sync_admin = (
            db.query(User)
            .filter(User.role == 'admin', User.is_bootstrap.is_(False))
            .order_by(User.id).first()
        )
        if sync_admin is None:
            _save_sync_state(db, False)
            return False
        sync_user = _archive_username(sync_admin)
        # 先以普通成员身份自动建立同步账号，让个人目录按 createUserDir 真正落盘；
        # 后续内部同步请求临时携带 archive-admin 组，普通网页请求不会获得该组。
        _sync_call(
            '/api/users?' + urlencode({'username': 'self'}),
            sync_user=sync_user, bootstrap=True,
        )
        political_status = dict(
            db.query(Student.student_no, Student.political_status).all()
        )
        desired = {}
        for user in db.query(User).filter(User.is_bootstrap.is_(False)).all():
            username = _archive_username(user)
            if username in desired:
                raise RuntimeError(f'班级云盘账号标识冲突：{username}')
            league_member = (
                not user.is_external
                and political_status.get(user.student_no) == LEAGUE_STATUS
            )
            desired[username] = (user, league_member)
        limits = _limits(db)
        remote = _sync_call('/api/users', sync_user=sync_user)
        if not isinstance(remote, list):
            _save_sync_state(db, False)
            return False
        # Quantum 不会在分配分组时自动建组。即使组内暂时没有成员，也先全部建好；
        # 已有组返回冲突属于正常情况，这样首次同步团员等角色时不会被 400 打断。
        for group in ARCHIVE_GROUPS:
            _sync_call(
                '/api/access/group', method='PUT',
                sync_user=sync_user,
                body={'group': group, 'members': [], 'create': True},
                allow_conflict=True,
            )
        remote_by_name = {
            account.get('username'): account
            for account in remote if account.get('username')
        }
        remote_names = set()
        for account in remote:
            username = account.get('username')
            if not username or username == 'anonymous':
                continue
            remote_names.add(username)
            if username not in desired:
                # 先确认文件目录已经销毁，再删 Quantum 账号。反过来的话账号先没，
                # 后续重试就无法再用 Quantum 正常清掉这份个人目录。
                _destroy_personal_space(username, sync_user)
                _sync_call(
                    '/api/users?' + urlencode({'username': username}),
                    sync_user=sync_user, method='DELETE', allow_conflict=True,
                )
        for username, (user, league_member) in desired.items():
            existing_scopes = (remote_by_name.get(username) or {}).get('scopes')
            scopes = _desired_scopes(
                user, limits, existing_scopes, league_member=league_member,
            )
            if username not in remote_names:
                _sync_call(
                    '/api/users', method='POST',
                    sync_user=sync_user,
                    body={'data': {
                        'username': username, 'loginMethod': 'proxy', 'scopes': scopes,
                    }},
                    allow_conflict=True,
                )
            else:
                _sync_call(
                    '/api/users?' + urlencode({'username': username}),
                    sync_user=sync_user, method='PATCH',
                    body={'which': ['scopes'], 'data': {'scopes': scopes}},
                )
            _sync_call(
                '/api/access/user-groups', sync_user=sync_user, method='PUT',
                body={'user': username, 'groups': _groups(user, league_member)},
            )
        _ensure_shared_quotas(limits, sync_user)
        _ensure_space_descriptions(desired, sync_user)
        _save_sync_state(db, True)
        return True
    except Exception as exc:
        print(f'[班级云盘] 账号暂未同步：{exc}', flush=True)
        try:
            _save_sync_state(db, False)
        except Exception as state_exc:
            print(f'[班级云盘] 无法记录同步失败状态：{state_exc}', flush=True)
        return False
    finally:
        db.close()


@router.get('/identity', include_in_schema=False)
def archive_identity(
    user: User = Depends(get_current_user), db=Depends(get_db),
):
    enabled, synced = _archive_flags(db)
    if not enabled:
        raise HTTPException(403, '班级云盘已关闭')
    if not synced:
        raise HTTPException(403, '班级云盘账号权限尚未完成同步')
    if getattr(user, 'via_pat', False) or user.must_change_password:
        raise HTTPException(403, '请登录班级系统并完成初始密码修改')
    return Response(status_code=204, headers={
        'X-Archive-User': _archive_username(user),
        'X-Archive-Groups': ','.join(_groups(user, _is_league_member(db, user))),
        'Cache-Control': 'no-store',
    })


# ---------- WebDAV：Basic Auth 用户名 + PAT / 通开密码 ----------

_DAV_BASIC_CHALLENGE = 'Basic realm="class-oa WebDAV", charset="UTF-8"'
_DAV_BEARER_CHALLENGE = 'Bearer realm="class-oa WebDAV"'
# 每台客户端的一次「初次建联」记一条 DAV 登录；后续读写不重复记。
# 内存去重即可：重启后第一次连接重新记一条，不会改变历史日志。
_dav_seen_clients: set[tuple] = set()
_dav_seen_lock = threading.Lock()
_DAV_USED_REFRESH_SECONDS = 3600
# 成功认证的短期缓存（5 秒）：Finder 大量并发 PROPFIND 时少跑几条数据库查询。
# IP 封禁和云盘开关不在这里缓存（每次请求仍检查）；令牌吊销/冻结最多延迟 5 秒生效。
_DAV_AUTH_CACHE_TTL = 5.0
_dav_auth_cache: dict[tuple[str, str], tuple[float, dict[str, str], tuple]] = {}
_dav_auth_cache_lock = threading.Lock()


def _dav_cache_lookup(key: tuple[str, str], now: float):
    with _dav_auth_cache_lock:
        entry = _dav_auth_cache.get(key)
        if entry is None:
            return None
        if entry[0] <= now:
            _dav_auth_cache.pop(key, None)
            return None
        return entry[1], entry[2]


def _dav_cache_store(key: tuple[str, str], headers: dict[str, str], credential_key: tuple) -> None:
    now = time.monotonic()
    with _dav_auth_cache_lock:
        if len(_dav_auth_cache) > 512:
            for old_key in [k for k, v in _dav_auth_cache.items() if v[0] <= now]:
                _dav_auth_cache.pop(old_key, None)
        _dav_auth_cache[key] = (now + _DAV_AUTH_CACHE_TTL, dict(headers), credential_key)


def clear_dav_auth_cache() -> None:
    """吊销令牌后清掉成功认证缓存，避免已吊销令牌在缓存窗口内继续放行。"""
    with _dav_auth_cache_lock:
        _dav_auth_cache.clear()


def _dav_unauthorized(detail: str = 'WebDAV 用户名或密码错误', *, bearer: bool = False):
    return HTTPException(
        status_code=401,
        detail=detail,
        headers={
            'WWW-Authenticate': _DAV_BEARER_CHALLENGE if bearer else _DAV_BASIC_CHALLENGE,
        },
    )


def _dav_ban_detail(ban, ip: str) -> str:
    if ban.expires_at is None:
        return f'此 IP（{ip}）已被封禁，请联系管理员。'
    return (
        f'此 IP（{ip}）已被封禁，将在 '
        f'{ban.expires_at.strftime("%Y-%m-%d %H:%M")} 后解封。'
    )


def _dav_record_failure(db, ip: str):
    """DAV 凭据错误也计入全局登录失败次数，达到阈值会临时封禁该 IP。"""
    count = record_failure(ip)
    threshold, ban_minutes = login_ban_values()
    if threshold <= 0 or count < threshold:
        return None
    if not is_ban_candidate(ip):
        print(f'[封禁] 跳过 {ip}：不是可封禁的地址（代理网段 / 非法值 / 未配可信网段）', flush=True)
        return None
    try:
        banned = ban_ip(
            db, ip, ban_minutes,
            reason=f'{settings.login_fail_window_minutes} 分钟内登录失败 {count} 次',
        )
        db.commit()
        clear_failures(ip)
        return banned
    except Exception as exc:
        db.rollback()
        print(f'[封禁] 写库失败，本次未封禁：{exc}', flush=True)
        return None


def _dav_invalid(db, ip: str, *, count_failure: bool = True, bearer: bool = False):
    if count_failure:
        banned = _dav_record_failure(db, ip)
        if banned is not None:
            raise HTTPException(403, _dav_ban_detail(banned, ip))
    raise _dav_unauthorized(bearer=bearer)


def _dav_basic_credentials(request: ApiRequest):
    """解析 Basic 头；格式不对/没带凭据返回 None（不记失败，客户端等 401 后重试）。"""
    auth = (request.headers.get('authorization') or '').strip()
    if not auth.lower().startswith('basic '):
        return None
    try:
        decoded = base64.b64decode(auth[6:].strip(), validate=True).decode('utf-8')
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None
    if ':' not in decoded:
        return None
    username, password = decoded.split(':', 1)
    username = username.strip()
    if not username or not password:
        return None
    return username, password


def _dav_note_login(db, user: User, ip: str,
                    credential_key: tuple, token_row: AccessToken | None) -> None:
    """同一令牌/账号在同一 IP 首次成功连接记一条 DAV 登录；后续读写只刷新令牌使用时间。

    不把 User-Agent 算进去：macOS Finder 首次连接会先后以 WebDAVLib 和 WebDAVFS
    两个标识发请求，按 UA 区分会把同一次登录记成两条。
    """
    key = (credential_key, ip)
    with _dav_seen_lock:
        first = key not in _dav_seen_clients
        if first:
            _dav_seen_clients.add(key)
    now = datetime.now()
    changed = False
    if first:
        user.last_login_at = now
        user.last_login_ip = ip
        db.add(AccountEvent(student_no=user.student_no, event='dav_login', ip=ip))
        clear_failures(ip)
        changed = True
    if token_row is not None and (
        token_row.last_used_at is None
        or (now - token_row.last_used_at).total_seconds() > _DAV_USED_REFRESH_SECONDS
    ):
        token_row.last_used_at = now
        changed = True
    if not changed:
        return
    try:
        db.commit()
    except Exception:
        db.rollback()
        if first:
            with _dav_seen_lock:
                _dav_seen_clients.discard(key)
        raise


@router.get('/dav-identity', include_in_schema=False)
def dav_identity(
    request: ApiRequest,
    db=Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """网关的 WebDAV 身份校验：Basic 用户名为 OA 账号，密码为任意有效 PAT 或通开密码。

    - 账号实际云盘权限（不按 PAT scope 收窄）
    - 遵守全局 IP 封禁、云盘/DAV 开关与同步状态、DAV 独立限流
    - 通开密码受 MASTER_PASSWORD_ALLOW_IPS 限制，与正常登录一样不额外留痕
    """
    ban = get_active_ban(db, ip)
    if ban is not None:
        raise HTTPException(403, _dav_ban_detail(ban, ip))
    if not runtime_config.get('dav_enabled'):
        raise HTTPException(403, '班级云盘 WebDAV 已关闭')
    enabled, synced = _archive_flags(db)
    if not enabled:
        raise HTTPException(403, '班级云盘已关闭')
    if not synced:
        raise HTTPException(403, '班级云盘账号权限尚未完成同步')

    wait = dav_guard.hit_ip(ip)
    if wait is not None:
        raise HTTPException(
            429,
            f'WebDAV 请求过于频繁，请 {wait} 秒后再试',
            headers={'Retry-After': str(wait), 'X-OA-DAV-Rate-Limited': '1'},
        )

    auth_header = (request.headers.get('authorization') or '').strip()
    cache_key = None
    if auth_header:
        cache_key = (hashlib.sha256(auth_header.encode('utf-8')).hexdigest(), ip)
        cached = _dav_cache_lookup(cache_key, time.monotonic())
        if cached is not None:
            cached_headers, cached_credential = cached
            wait = dav_guard.hit_principal(cached_credential)
            if wait is not None:
                raise HTTPException(
                    429,
                    f'WebDAV 请求过于频繁，请 {wait} 秒后再试',
                    headers={'Retry-After': str(wait), 'X-OA-DAV-Rate-Limited': '1'},
                )
            return Response(status_code=204, headers=cached_headers)

    token_row = None
    if auth_header.lower().startswith('bearer '):
        raw_token = auth_header[7:].strip()
        if not raw_token:
            raise _dav_unauthorized('需要访问令牌', bearer=True)
        pair = (
            db.query(AccessToken, User, Student.political_status)
            .join(User, AccessToken.user_id == User.id)
            .outerjoin(Student, Student.student_no == User.student_no)
            .filter(AccessToken.token_hash == hash_token(raw_token))
            .first()
        )
        if pair is None:
            _dav_invalid(db, ip, bearer=True)
        token_row, user, political_status = pair
        now = datetime.now()
        if (
            token_row.revoked_at is not None
            or (token_row.expires_at is not None and token_row.expires_at <= now)
        ):
            raise _dav_unauthorized('访问令牌无效或已过期', bearer=True)
        credential_key = ('pat', token_row.id)
    else:
        credentials = _dav_basic_credentials(request)
        if credentials is None:
            raise _dav_unauthorized('需要 WebDAV 用户名和密码')
        username, password = credentials

        master_ok = (
            master_password_allowed_from(ip)
            and verify_master_password(password, settings.master_password)
        )
        if master_ok:
            found = (
                db.query(User, Student.political_status)
                .outerjoin(Student, Student.student_no == User.student_no)
                .filter(User.student_no == username)
                .first()
            )
            if found is None:
                _dav_invalid(db, ip)
            user, political_status = found
            credential_key = ('master', user.id)
        else:
            pair = (
                db.query(AccessToken, User, Student.political_status)
                .join(User, AccessToken.user_id == User.id)
                .outerjoin(Student, Student.student_no == User.student_no)
                .filter(AccessToken.token_hash == hash_token(password))
                .first()
            )
            if pair is None or pair[1].student_no != username:
                _dav_invalid(db, ip)
            token_row, user, political_status = pair
            now = datetime.now()
            if (
                token_row.revoked_at is not None
                or (token_row.expires_at is not None and token_row.expires_at <= now)
            ):
                # 已吊销/过期的令牌不是猜密码，不计入自动封禁；仍受 IP 限流约束
                raise _dav_unauthorized('访问令牌无效或已过期')
            credential_key = ('pat', token_row.id)

    if user.is_frozen:
        raise HTTPException(403, '账号已被冻结，请联系管理员')
    if user.must_change_password:
        raise HTTPException(403, '请登录班级系统并完成初始密码修改')

    wait = dav_guard.hit_principal(credential_key)
    if wait is not None:
        raise HTTPException(
            429,
            f'WebDAV 请求过于频繁，请 {wait} 秒后再试',
            headers={'Retry-After': str(wait), 'X-OA-DAV-Rate-Limited': '1'},
        )

    league_member = not user.is_external and political_status == LEAGUE_STATUS
    headers = {
        'X-Archive-User': _archive_username(user),
        'X-Archive-Groups': ','.join(_groups(user, league_member)),
        'Cache-Control': 'no-store',
    }
    _dav_note_login(db, user, ip, credential_key, token_row)
    if cache_key is not None:
        _dav_cache_store(cache_key, headers, credential_key)
    return Response(status_code=204, headers=headers)


class ArchiveLimitsUpdate(BaseModel):
    enabled: bool = True
    personal_student_mb: int = Field(gt=0, le=1024 * 1024)
    personal_committee_mb: int = Field(gt=0, le=1024 * 1024)
    public_gb: float = Field(gt=0, le=1024 * 1024)
    work_gb: float = Field(gt=0, le=1024 * 1024)
    league_gb: float = Field(gt=0, le=1024 * 1024)
    management_gb: float = Field(gt=0, le=1024 * 1024)
    announcement_gb: float = Field(gt=0, le=1024 * 1024)


def _limits_payload(db) -> dict:
    limits = _limits(db)
    return {
        'enabled': archive_enabled(db),
        'personal_student_mb': limits['personal_student'] // MB,
        'personal_committee_mb': limits['personal_committee'] // MB,
        'public_gb': limits['public'] / GB,
        'work_gb': limits['work'] / GB,
        'league_gb': limits['league'] / GB,
        'management_gb': limits['management'] / GB,
        'announcement_gb': limits['announcement'] / GB,
    }


@router.get('/limits', summary='读取班级云盘开关与空间限额（仅管理员）')
def get_archive_limits(_: User = Depends(admin_required), db=Depends(get_db)):
    return _limits_payload(db)


@router.put('/limits', summary='修改班级云盘开关与空间限额（仅管理员）')
def save_archive_limits(
    data: ArchiveLimitsUpdate,
    user: User = Depends(admin_required),
    db=Depends(get_db),
):
    values = {
        'personal_student': data.personal_student_mb * MB,
        'personal_committee': data.personal_committee_mb * MB,
        'public': round(data.public_gb * GB),
        'work': round(data.work_gb * GB),
        'league': round(data.league_gb * GB),
        'management': round(data.management_gb * GB),
        'announcement': round(data.announcement_gb * GB),
    }
    for key, value in values.items():
        db.merge(RuntimeSetting(key=LIMIT_KEYS[key], value=str(value)))
    db.merge(RuntimeSetting(key=ENABLED_KEY, value='1' if data.enabled else '0'))
    log_operation(
        db, user, '修改班级云盘设置', target='班级云盘',
        detail=(
            f'功能{"开启" if data.enabled else "关闭"}；'
            f'普通账号个人空间 {data.personal_student_mb} MB，'
            f'班委及以上个人空间 {data.personal_committee_mb} MB，'
            f'公共空间 {data.public_gb:g} GB，工作空间 {data.work_gb:g} GB，'
            f'支部空间 {data.league_gb:g} GB，管理空间 {data.management_gb:g} GB，'
            f'公告空间 {data.announcement_gb:g} GB'
        ),
    )
    db.commit()
    if data.enabled:
        reconcile_archive_accounts()
    return _limits_payload(db)


@router.post('/prepare')
def prepare_archive(
    user: User = Depends(get_current_user),
    db=Depends(get_db),
):
    """管理员进入时授予管理员组目录入口。"""
    if not archive_enabled(db):
        raise HTTPException(403, '班级云盘已关闭')
    if not _is_archive_admin(user):
        if not archive_sync_ok(db):
            raise HTTPException(503, '班级云盘账号权限同步失败，请稍后重试')
        return {'archive_admin': False}

    if not reconcile_archive_accounts():
        raise HTTPException(503, '班级云盘账号权限同步失败，请稍后重试')
    username = _archive_username(user)
    groups = _groups(user, _is_league_member(db, user))
    # 通过内部受信路径维护管理员作用域；普通请求不开放 Quantum 用户设置接口。
    user_query = urlencode({'username': 'self'})
    account = _user_call(
        username, groups, '/api/users?' + user_query, method='GET',
    )
    scopes = account.get('scopes') or []
    if scopes:
        for scope in scopes:
            scope.setdefault('permissions', {}).update(
                view=True, download=True, create=True, modify=True, delete=True,
            )
        _user_call(
            username, groups,
            '/api/users?' + urlencode({'username': account['username']}),
            method='PATCH',
            body={'which': ['scopes'], 'data': {'scopes': scopes}},
        )
    return {'archive_admin': True}

# ---------- 管理员向个人空间单次下发文件 ----------

PUSH_DIR = Path(os.environ.get('PUSH_DIR') or (BASE_DIR / 'data' / 'personal_push'))
PUSH_DIR.mkdir(parents=True, exist_ok=True)
PUSH_TIMEOUT_SECONDS = 120


def _sanitize_push_filename(raw: str | None) -> str:
    name = os.path.basename((raw or '').replace('\\', '/')).strip()
    if not name or name in ('.', '..') or '\x00' in name:
        raise HTTPException(400, '文件名无效')
    if len(name.encode('utf-8')) > 220:
        raise HTTPException(400, '文件名过长')
    return name


def _sanitize_push_target_dir(raw: str | None) -> str:
    value = (raw or '').strip().strip('/')
    if not value:
        return '下发文件'
    parts = [part.strip() for part in value.split('/') if part.strip()]
    if not parts or any(part in ('.', '..') or '\\' in part or '\x00' in part for part in parts):
        raise HTTPException(400, '目标目录无效')
    result = '/'.join(parts)
    if len(result.encode('utf-8')) > 200:
        raise HTTPException(400, '目标目录过长')
    return result


def _push_user_request(
    username: str,
    groups: list[str],
    path: str,
    *,
    method: str = 'GET',
    body=None,
    content: bytes | None = None,
    extra_headers: dict | None = None,
):
    """以目标账号身份调用 Quantum 内部接口；失败抛带 HTTP 状态的 RuntimeError。

    与 `_user_call` 的区别是给大文件上传留更长超时，并允许带 X-File-Total-Size，
    让 Quantum 走「先写临时文件再原子替换」的分支（同名覆盖时更安全）。
    """
    secret = _sync_secret()
    if not secret:
        raise RuntimeError('未配置班级云盘同步密钥')
    base = os.getenv('OA_SPACE_GATEWAY', 'http://127.0.0.1:5188').rstrip('/')
    data = content if content is not None else (
        None if body is None else json.dumps(body).encode()
    )
    headers = {
        'X-OA-Archive-Sync': secret,
        'X-OA-Archive-User': username,
        'X-OA-Archive-Groups': ','.join(groups),
    }
    if content is not None:
        headers['Content-Type'] = 'application/octet-stream'
    if extra_headers:
        headers.update(extra_headers)
    request = Request(base + '/space/_user' + path, data=data, method=method, headers=headers)
    try:
        with urlopen(request, timeout=PUSH_TIMEOUT_SECONDS) as response:
            raw = response.read()
            return json.loads(raw) if raw else None
    except HTTPError as exc:
        detail = ''
        try:
            detail = exc.read().decode('utf-8', 'ignore')[:160]
        except Exception:
            pass
        raise RuntimeError(f'HTTP {exc.code}：{detail}' if detail else f'HTTP {exc.code}') from exc
    except URLError as exc:
        if isinstance(exc.reason, TimeoutError) or 'timed out' in str(exc.reason).lower():
            raise RuntimeError('写入超时') from exc
        raise RuntimeError(f'连接云盘失败：{exc.reason}') from exc
    except TimeoutError as exc:
        raise RuntimeError('写入超时') from exc


def _push_error_text(exc: Exception) -> str:
    msg = str(exc)
    if 'HTTP 507' in msg:
        return '个人空间配额不足'
    if 'HTTP 413' in msg:
        return '文件超过云盘允许的大小'
    if 'HTTP 403' in msg:
        return '云盘权限不足或账号不可用'
    if 'HTTP 409' in msg:
        return '目标路径冲突'
    if 'HTTP 404' in msg:
        return '个人空间目录不存在，请稍后重试'
    if '超时' in msg:
        return '写入超时'
    return f'写入失败（{msg[:120]}）'


def _push_file_to_personal_space(
    user: User, groups: list[str], *, content: bytes, filename: str, target_dir: str,
) -> None:
    username = _archive_username(user)
    dir_path = '/' + target_dir
    file_path = f'{dir_path}/{filename}'
    # 目录创建不带 override：已存在的目录会返回 409，直接视为就绪继续传文件；
    # 这样即使目标路径是个同名文件，也不会被 Quantum 的 override 删掉改成目录。
    dir_query = urlencode({
        'source': '个人空间', 'path': dir_path, 'isDir': 'true',
    })
    try:
        _push_user_request(username, groups, '/api/resources?' + dir_query, method='POST', content=b'')
    except RuntimeError as exc:
        if 'HTTP 409' not in str(exc):
            raise
    file_query = urlencode({
        'source': '个人空间', 'path': file_path, 'override': 'true',
    })
    _push_user_request(
        username, groups, '/api/resources?' + file_query, method='POST',
        content=content, extra_headers={'X-File-Total-Size': str(len(content))},
    )


def _personal_push_record(batch: PersonalPushBatch) -> dict:
    return {
        'id': batch.id,
        'filename': batch.original_name,
        'size': batch.size or 0,
        'target_dir': batch.target_dir,
        'created_by_no': batch.created_by_no,
        'created_by_name': batch.created_by_name or '',
        'notified': bool(batch.notified),
        'success_count': batch.success_count or 0,
        'failure_count': batch.failure_count or 0,
        'created_at': batch.created_at,
        'download_url': f'/api/space/pushes/{batch.id}/download',
    }


@router.get('/pushes', response_model=list[PersonalPushRecord], summary='个人空间下发留样列表（仅管理员）')
def list_personal_pushes(
    _: User = Depends(admin_required),
    db=Depends(get_db),
):
    rows = (
        db.query(PersonalPushBatch)
        .order_by(PersonalPushBatch.created_at.desc(), PersonalPushBatch.id.desc())
        .all()
    )
    return [_personal_push_record(row) for row in rows]


@router.get('/pushes/{batch_id}/download', summary='下载个人空间下发留样文件（仅管理员）')
def download_personal_push_sample(
    batch_id: int,
    _: User = Depends(admin_required),
    db=Depends(get_db),
):
    batch = db.get(PersonalPushBatch, batch_id)
    if batch is None:
        raise HTTPException(404, '下发记录不存在')
    file_path = PUSH_DIR / os.path.basename(batch.file_name)
    if not file_path.exists():
        raise HTTPException(404, '留样文件不存在')
    return FileResponse(
        str(file_path),
        media_type=guess_media_type(batch.file_name, batch.original_name),
        filename=batch.original_name,
        content_disposition_type='attachment',
    )


@router.post('/pushes', response_model=PersonalPushCreated, summary='向个人空间下发单个文件（仅管理员）')
async def create_personal_push(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    targets: str = Form(...),
    target_dir: str = Form('下发文件'),
    notify_users: bool = Form(True, alias='notify'),
    user: User = Depends(admin_required),
    db=Depends(get_db),
    ip: str = Depends(get_client_ip),
):
    """把一个文件复制到所选账号的个人空间，单次只接受一个文件

    目标目录默认「下发文件」，同名文件覆盖；每个目标账号写成功/失败分别记录。
    文件会先存一份留样到 PUSH_DIR，之后管理员可在「个人空间下发」里下载原件。
    """
    if not archive_enabled(db):
        raise HTTPException(403, '班级云盘已关闭')

    filename = _sanitize_push_filename(file.filename)
    target_dir = _sanitize_push_target_dir(target_dir)

    try:
        raw_targets = json.loads(targets)
    except (TypeError, ValueError):
        raise HTTPException(400, '下发对象格式无效')
    if not isinstance(raw_targets, list):
        raise HTTPException(400, '下发对象格式无效')
    target_nos = list(dict.fromkeys(
        str(item).strip() for item in raw_targets if str(item).strip()
    ))
    if not target_nos:
        raise HTTPException(400, '请至少选择一个下发对象')

    content = await file.read(MAX_ATTACHMENT_BYTES + 1)
    if len(content) > MAX_ATTACHMENT_BYTES:
        raise HTTPException(400, '文件不能超过 50MB')

    users_by_no = {
        row.student_no: row
        for row in db.query(User).filter(User.student_no.in_(target_nos)).all()
    }
    political = dict(
        db.query(Student.student_no, Student.political_status)
        .filter(Student.student_no.in_(target_nos))
        .all()
    )

    results: list[dict] = []
    for student_no in target_nos:
        target = users_by_no.get(student_no)
        if target is None or getattr(target, 'is_bootstrap', False):
            results.append({
                'student_no': student_no, 'name': '', 'success': False, 'error': '账号不存在',
            })
            continue
        name = display_name(db, target)
        if target.is_frozen:
            results.append({
                'student_no': student_no, 'name': name, 'success': False, 'error': '账号已冻结',
            })
            continue
        league_member = (
            not target.is_external and political.get(student_no) == LEAGUE_STATUS
        )
        groups = _groups(target, league_member)
        try:
            _push_file_to_personal_space(
                target, groups, content=content, filename=filename, target_dir=target_dir,
            )
        except Exception as exc:
            results.append({
                'student_no': student_no, 'name': name, 'success': False,
                'error': _push_error_text(exc),
            })
        else:
            results.append({
                'student_no': student_no, 'name': name, 'success': True, 'error': '',
            })

    success_count = sum(1 for item in results if item['success'])
    failure_count = len(results) - success_count
    stored_name = f'{uuid.uuid4().hex}{Path(filename).suffix}'
    PUSH_DIR.mkdir(parents=True, exist_ok=True)
    sample_path = PUSH_DIR / stored_name
    sample_path.write_bytes(content)

    now = datetime.now()
    batch = PersonalPushBatch(
        file_name=stored_name,
        original_name=filename,
        size=len(content),
        target_dir=target_dir,
        created_by_no=user.student_no,
        created_by_name=display_name(db, user),
        notified=bool(notify_users),
        success_count=success_count,
        failure_count=failure_count,
        results=results,
        created_at=now,
    )
    db.add(batch)
    db.flush()
    batch_id = batch.id
    failed_note = ''
    failures = [item for item in results if not item['success']]
    if failures:
        failed_note = '；失败：' + '，'.join(
            f"{item['student_no']}({item['error']})" for item in failures
        )
    try:
        log_operation(
            db, user, '下发文件到个人空间',
            target=f'个人空间/{target_dir}/{filename}',
            detail=(
                f"成功 {success_count} 人，失败 {failure_count} 人；"
                f"{'发送通知' if notify_users else '不发送通知'}{failed_note}"
            ),
            ip=ip,
        )
        db.commit()
    except Exception:
        db.rollback()
        sample_path.unlink(missing_ok=True)
        raise

    if notify_users:
        page = '/space?path=' + quote(f'个人空间/{target_dir}/{filename}', safe='')
        body = f'管理员已将「{filename}」下发到你的个人空间「{target_dir}」，可在班级云盘查看。'
        for item in results:
            if not item['success']:
                continue
            try:
                notify(
                    db, background, recipients(db, only_no=item['student_no']),
                    f'收到新文件：{filename}', body, level='active', page=page,
                )
            except Exception as exc:
                print(f"[个人空间下发] 发送通知失败 {item['student_no']}: {exc!r}", flush=True)

    record = _personal_push_record(batch)
    record['results'] = results
    return record

