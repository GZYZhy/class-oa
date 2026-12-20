"""可选工作存档的身份确认，由存档代理在转发前调用。"""
import os

from fastapi import APIRouter, Depends, HTTPException, Response

from ..models import User
from .deps import get_current_user, is_admin, is_committee

router = APIRouter(prefix='/api/work-archive', tags=['工作存档'])


@router.get('/identity', include_in_schema=False)
def archive_identity(user: User = Depends(get_current_user)):
    if os.getenv('OA_WORK_ARCHIVE_ENABLED') != '1':
        raise HTTPException(403, '工作存档未启用')
    if getattr(user, 'via_pat', False) or user.must_change_password:
        raise HTTPException(403, '请登录班级系统并完成初始密码修改')

    groups = ['oa-member']
    if not user.is_external:
        groups.append('oa-class')
    if is_committee(user):
        groups.append('oa-committee')
    archive_admins = os.getenv('OA_WORK_ARCHIVE_ADMIN_IDS', '').split(',')
    if is_admin(user) and str(user.id) in {value.strip() for value in archive_admins}:
        groups.append('archive-admin')
    if user.created_at is None:
        raise HTTPException(403, '账号缺少创建时间，无法关联存档身份')
    # 账号 ID 和创建时间组合，避免删除后重用 ID 时继承旧权限。
    archive_user = f"oa-{user.id}-{user.created_at:%Y%m%d%H%M%S%f}"
    return Response(status_code=204, headers={
        'X-Archive-User': archive_user,
        'X-Archive-Groups': ','.join(groups),
        'Cache-Control': 'no-store',
    })
