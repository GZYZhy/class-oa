"""班级云盘的 OA 身份桥接。"""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from fastapi import APIRouter, Depends, HTTPException, Request as HTTPRequest, Response
from pydantic import BaseModel, Field

from ..database import SessionLocal, get_db
from ..models import RuntimeSetting, User
from ..services.log_service import log_operation
from .deps import admin_required, get_current_user, is_admin, is_committee

router = APIRouter(prefix='/api/work-archive', tags=['班级云盘'])
ENABLED_KEY = 'work_archive_enabled'
SYNC_OK_KEY = 'work_archive_sync_ok'
MB = 1024 * 1024
GB = 1024 * MB
SHARED_SPACES = ('公共空间', '工作空间', '管理空间', '公告空间')
DEFAULT_LIMITS = {
    'personal_student': 200 * MB,
    'personal_committee': GB,
    'public': 10 * GB,
    'work': 10 * GB,
    'management': 10 * GB,
    'announcement': 10 * GB,
}
LIMIT_KEYS = {
    key: f'work_archive_quota_{key}_bytes' for key in DEFAULT_LIMITS
}
SHARED_LIMIT_KEYS = {
    '公共空间': 'public',
    '工作空间': 'work',
    '管理空间': 'management',
    '公告空间': 'announcement',
}
SHARED_DESCRIPTIONS = {
    '公共空间': '权限：全体账号可读写。',
    '工作空间': '权限：班委及以上（含域外）可读写；普通学生不可访问。',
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


def _save_sync_state(db, ok: bool) -> None:
    """单独落盘同步状态，不和同步过程中的其它数据库事务混在一起。"""
    db.rollback()
    db.merge(RuntimeSetting(key=SYNC_OK_KEY, value='1' if ok else '0'))
    db.commit()


def _is_archive_admin(user: User) -> bool:
    allowed = {value.strip() for value in os.getenv('OA_WORK_ARCHIVE_ADMIN_IDS', '').split(',')}
    allowed.discard('')
    return is_admin(user) and (not allowed or str(user.id) in allowed)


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
    secret_file = os.getenv('OA_WORK_ARCHIVE_SYNC_SECRET_FILE', '').strip()
    if secret_file:
        try:
            with open(secret_file, encoding='utf-8') as fh:
                secret = fh.read().strip()
        except OSError as exc:
            raise RuntimeError('无法读取班级云盘同步密钥') from exc
        if secret:
            return secret
        raise RuntimeError('班级云盘同步密钥为空')
    return os.getenv('OA_WORK_ARCHIVE_SYNC_SECRET', '').strip()


def _groups(user: User) -> list[str]:
    groups = ['oa-member']
    if not user.is_external:
        groups.append('oa-class')
        if (user.role or 'student') == 'student':
            groups.append('students-only')
    if is_committee(user):
        groups.append('oa-committee')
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
    if is_committee(user):
        scopes.append(shared('工作空间'))
    if is_admin(user):
        scopes.append(shared('管理空间'))
    scopes.append(shared('公告空间', writable=is_committee(user)))
    return scopes


def _sync_call(
    path: str, *, sync_user: str, method='GET', body=None, content: bytes | None = None,
    allow_conflict=False, bootstrap=False,
):
    secret = _sync_secret()
    if not secret:
        raise RuntimeError('未配置班级云盘同步密钥')
    base = os.getenv('OA_WORK_ARCHIVE_GATEWAY', 'http://127.0.0.1:5188').rstrip('/')
    data = content if content is not None else (
        None if body is None else json.dumps(body).encode()
    )
    request = Request(
        base + ('/work-files/_bootstrap' if bootstrap else '/work-files/_sync') + path,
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
    base = os.getenv('OA_WORK_ARCHIVE_GATEWAY', 'http://127.0.0.1:5188').rstrip('/')
    raw = content if content is not None else (
        None if body is None else json.dumps(body).encode()
    )
    request = Request(
        base + '/work-files/_user' + path, data=raw, method=method,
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
    for username, user in desired.items():
        content = f'个人空间\n权限：仅账号 {user.student_no} 本人可读写。\n'.encode()
        _user_call(
            username, _groups(user),
            '/api/resources?' + urlencode({
                'source': '个人空间', 'path': '/权限说明.txt',
            }),
            method='POST', content=content, allow_conflict=True,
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
        # 随后的管理员路由会把它提升为 archive-admin 组。
        _sync_call(
            '/api/users?' + urlencode({'username': 'self'}),
            sync_user=sync_user, bootstrap=True,
        )
        desired = {}
        for user in db.query(User).filter(User.is_bootstrap.is_(False)).all():
            username = _archive_username(user)
            if username in desired:
                raise RuntimeError(f'班级云盘账号标识冲突：{username}')
            desired[username] = user
        limits = _limits(db)
        remote = _sync_call('/api/users', sync_user=sync_user)
        if not isinstance(remote, list):
            _save_sync_state(db, False)
            return False
        # 这个组即使暂时没有成员也应出现在 Quantum 的用户组选择器中。
        _sync_call(
            '/api/access/group', method='PUT',
            sync_user=sync_user,
            body={'group': 'students-only', 'members': [], 'create': True},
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
                _sync_call(
                    '/api/users?' + urlencode({'username': username}),
                    sync_user=sync_user, method='DELETE', allow_conflict=True,
                )
        for username, user in desired.items():
            existing_scopes = (remote_by_name.get(username) or {}).get('scopes')
            scopes = _desired_scopes(user, limits, existing_scopes)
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
                body={'user': username, 'groups': _groups(user)},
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
    if not archive_enabled(db):
        raise HTTPException(403, '班级云盘已关闭')
    if not archive_sync_ok(db):
        raise HTTPException(403, '班级云盘账号权限尚未完成同步')
    if getattr(user, 'via_pat', False) or user.must_change_password:
        raise HTTPException(403, '请登录班级系统并完成初始密码修改')
    return Response(status_code=204, headers={
        'X-Archive-User': _archive_username(user),
        'X-Archive-Groups': ','.join(_groups(user)),
        'Cache-Control': 'no-store',
    })


class ArchiveLimitsUpdate(BaseModel):
    enabled: bool = True
    personal_student_mb: int = Field(gt=0, le=1024 * 1024)
    personal_committee_mb: int = Field(gt=0, le=1024 * 1024)
    public_gb: float = Field(gt=0, le=1024 * 1024)
    work_gb: float = Field(gt=0, le=1024 * 1024)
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
            f'管理空间 {data.management_gb:g} GB，公告空间 {data.announcement_gb:g} GB'
        ),
    )
    db.commit()
    if data.enabled:
        reconcile_archive_accounts()
    return _limits_payload(db)


def _gateway_call(cookie: str, path: str, *, method='GET', body=None, allow_conflict=False):
    base = os.getenv('OA_WORK_ARCHIVE_GATEWAY', 'http://127.0.0.1:5188').rstrip('/')
    data = None if body is None else json.dumps(body).encode()
    request = Request(
        base + path, data=data, method=method,
        headers={'Cookie': cookie, 'Content-Type': 'application/json'},
    )
    try:
        with urlopen(request, timeout=5) as response:
            raw = response.read()
            return json.loads(raw) if raw else None
    except HTTPError as exc:
        if allow_conflict and exc.code == 409:
            return None
        raise HTTPException(503, '班级云盘暂时不可用，请稍后重试') from exc
    except (URLError, TimeoutError, ValueError) as exc:
        raise HTTPException(503, '无法连接班级云盘，请检查服务是否启动') from exc


@router.post('/prepare')
def prepare_archive(
    request: HTTPRequest,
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
    cookie = request.headers.get('cookie', '')
    # 这次请求会通过代理创建 Quantum 账号并同步 archive-admin 组。
    user_query = urlencode({'username': 'self'})
    account = _gateway_call(cookie, '/work-files/api/users?' + user_query)
    scopes = account.get('scopes') or []
    if scopes:
        for scope in scopes:
            scope.setdefault('permissions', {}).update(
                view=True, download=True, create=True, modify=True, delete=True,
            )
        _gateway_call(
            cookie, '/work-files/api/users?' + urlencode({'username': account['username']}),
            method='PATCH',
            body={'which': ['scopes'], 'data': {'scopes': scopes}},
        )
    return {'archive_admin': True}
