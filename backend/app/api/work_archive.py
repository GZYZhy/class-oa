"""可选工作存档的 OA 身份桥接。"""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from fastapi import APIRouter, Depends, HTTPException, Request as HTTPRequest, Response

from ..database import SessionLocal
from ..models import User
from .deps import get_current_user, is_admin, is_committee

router = APIRouter(prefix='/api/work-archive', tags=['工作存档'])


def _enabled() -> bool:
    return os.getenv('OA_WORK_ARCHIVE_ENABLED') == '1'


def _is_archive_admin(user: User) -> bool:
    allowed = {value.strip() for value in os.getenv('OA_WORK_ARCHIVE_ADMIN_IDS', '').split(',')}
    return is_admin(user) and str(user.id) in allowed


def _archive_username(user: User) -> str:
    """使用 OA 唯一登录名；仅对 Quantum 不接受的路径字符做转义。"""
    username = quote(user.student_no, safe='')
    if username.lower() == 'anonymous':
        username = 'oa-anonymous'
    return username.replace('..', '%2E%2E')


def _groups(user: User) -> list[str]:
    groups = ['oa-member']
    if not user.is_external:
        groups.append('oa-class')
    if is_committee(user):
        groups.append('oa-committee')
    if _is_archive_admin(user):
        groups.append('archive-admin')
    return groups


def _sync_call(path: str, *, method='GET', body=None, allow_conflict=False):
    secret = os.getenv('OA_WORK_ARCHIVE_SYNC_SECRET', '')
    if not secret:
        raise RuntimeError('未配置存档账号同步密钥')
    base = os.getenv('OA_WORK_ARCHIVE_GATEWAY', 'http://127.0.0.1:5188').rstrip('/')
    data = None if body is None else json.dumps(body).encode()
    request = Request(
        base + '/work-files/_sync' + path, data=data, method=method,
        headers={
            'X-OA-Archive-Sync': secret,
            'Content-Type': 'application/json',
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


def reconcile_archive_accounts() -> bool:
    """以 OA 用户表为准对齐 Quantum 账号与角色组；可选服务异常不阻塞 OA。"""
    if not _enabled() or not os.getenv('OA_WORK_ARCHIVE_SYNC_SECRET'):
        return False
    db = SessionLocal()
    try:
        desired = {
            _archive_username(user): user
            for user in db.query(User).filter(User.is_bootstrap.is_(False)).all()
        }
        remote = _sync_call('/api/users')
        if not isinstance(remote, list):
            return False
        remote_names = set()
        for account in remote:
            username = account.get('username')
            if not username or username == 'anonymous':
                continue
            remote_names.add(username)
            if username not in desired:
                _sync_call(
                    '/api/users?' + urlencode({'username': username}),
                    method='DELETE', allow_conflict=True,
                )
        for username, user in desired.items():
            if username not in remote_names:
                _sync_call(
                    '/api/users', method='POST',
                    body={'data': {'username': username, 'loginMethod': 'proxy'}},
                    allow_conflict=True,
                )
            _sync_call(
                '/api/access/user-groups', method='PUT',
                body={'user': username, 'groups': _groups(user)},
            )
        return True
    except Exception as exc:
        print(f'[工作存档] 账号暂未同步：{exc}', flush=True)
        return False
    finally:
        db.close()


@router.get('/identity', include_in_schema=False)
def archive_identity(user: User = Depends(get_current_user)):
    if not _enabled():
        raise HTTPException(403, '工作存档未启用')
    if getattr(user, 'via_pat', False) or user.must_change_password:
        raise HTTPException(403, '请登录班级系统并完成初始密码修改')
    return Response(status_code=204, headers={
        'X-Archive-User': _archive_username(user),
        'X-Archive-Groups': ','.join(_groups(user)),
        'Cache-Control': 'no-store',
    })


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
        raise HTTPException(503, '工作存档暂时不可用，请稍后重试') from exc
    except (URLError, TimeoutError, ValueError) as exc:
        raise HTTPException(503, '无法连接工作存档，请检查可选服务是否启动') from exc


@router.post('/prepare')
def prepare_archive(
    request: HTTPRequest,
    user: User = Depends(get_current_user),
):
    """管理员进入时授予管理员组目录入口。"""
    if not _enabled():
        raise HTTPException(403, '工作存档未启用')
    if not _is_archive_admin(user):
        return {'archive_admin': False}

    reconcile_archive_accounts()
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
    sources = _gateway_call(cookie, '/work-files/api/settings/sources')
    for source in sources or {}:
        query = urlencode({'source': source, 'path': '/'})
        _gateway_call(
            cookie, '/work-files/api/access?' + query, method='POST',
            body={'allow': True, 'ruleCategory': 'group', 'value': 'archive-admin'},
            allow_conflict=True,
        )

    return {'archive_admin': True}
