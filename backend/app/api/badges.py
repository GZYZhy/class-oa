"""侧边菜单红点的计数接口

三类红点（通知未读 / 待我审核 / 站内信未读）合成一个接口返回：前端每换一次页面
都要刷一次，合成一个省掉一半请求；更要紧的是「哪些算待办」这个口径是按角色分叉的，
集中在一处写清楚，比散在通知、审核两个模块里各写一半好维护。
"""

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (
    ArchiveViewRequest,
    CertificateRequest,
    SubmissionRequest,
    ChangeRequest,
    EvPassRequest,
    ExportRequest,
    Feedback,
    LeaveRequest,
    SignPhotoRequest,
    User,
)
from ..services import unread_count
from ..services.inbox_service import unread_count as inbox_unread_count
from ..services.review_flow import ADMIN_TODO
from .deps import get_current_user

router = APIRouter(prefix="/api/badges", tags=["未读红点"])


@router.get("", summary="菜单红点计数")
def get_badges(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """返回 {"notice_unread": 通知未读数, "inbox_unread": 站内信未读数,
    "review_tabs": 各分类待办数, "review_pending": 待办合计}

    notice_unread 和 inbox_unread 是两回事，不合并：前者数的是「通知公告里有几篇
    没看」，点进去是文章列表；后者数的是「收件箱里几条没看」，点进去是消息流水。
    同一条通知在这两处各算一次是有意的 —— 一个页面一个口径。

    review_tabs 的键就是审核页的 tab 名，审核页每个 tab 上各显示自己那个数字。

    leave / evpass / export / certificate / signphoto **只给管理员算**：这几类只有管理员能批
    （leaves.py、ev_passes.py、exports.py、certificates.py、sign_photos.py 的
    approve/reject 都是 admin_required），给班委也算上的话，
    红点数字虚高、点进去却批不了。

    三个办件（leave / evpass / certificate）数的是 **ADMIN_TODO**（待受理 + 已受理），
    不是单单一档 pending：办件多了「受理」这一步，受理后状态就变成 accepted 了，
    只数 pending 的话管理员一受理，红点当场减一、而这件事其实还等着他批。
    这个口径和审核页「待处理」那一档（列表接口的 status=open）、
    以及「删学生时的未办结拦截」同源，见 services/review_flow.py。

    review_pending 是 review_tabs 的和，不再单独算一遍 —— 菜单上的数字和
    点进去各 tab 的数字同源，不会出现「菜单显示 3、每个 tab 都是 0」这种对不上的情况。

    这些计数直接 COUNT 出数，不走各家的列表接口 —— 那些列表都没有分页、
    一次返回全部行，为了拿一个数字拉全表不划算。
    """
    # 能进审核页的都是班委及以上：信息修改班委就能批，反馈的待办（未读）是全员都能处理的
    review_tabs = {
        "change": _count(db, ChangeRequest, "pending"),
        "feedback": _count(db, Feedback, "unread"),
        "leave": 0,
        "evpass": 0,
        "export": 0,
        "certificate": 0,
        "submission": 0,
        "signphoto": 0,
        "archive": 0,
    }
    if user.role == "admin":
        # 三个办件都走管理员审批，且都有受理环节（口径见上面的 ADMIN_TODO）
        review_tabs["leave"] = _count(db, LeaveRequest, ADMIN_TODO)
        # 电动车通行证也走管理员审批（ev_passes.py 的 approve/reject 都是 admin_required）
        review_tabs["evpass"] = _count(db, EvPassRequest, ADMIN_TODO)
        # 导出申请：管理员审批
        review_tabs["export"] = _count(db, ExportRequest, "pending")
        # 证明开具：管理员审批
        review_tabs["certificate"] = _count(db, CertificateRequest, ADMIN_TODO)
        review_tabs["submission"] = _count(db, SubmissionRequest, ADMIN_TODO)
        # 签字查看申请：管理员审批
        review_tabs["signphoto"] = _count(db, SignPhotoRequest, "pending")
        # 完整档案查看申请：管理员审批
        review_tabs["archive"] = _count(db, ArchiveViewRequest, "pending")

    return {
        "notice_unread": unread_count(db, user.student_no),
        "inbox_unread": inbox_unread_count(db, user.student_no),
        "review_tabs": review_tabs,
        "review_pending": sum(review_tabs.values()),
    }


def _count(db: Session, model, status: str | tuple[str, ...]) -> int:
    """数某个模型里处于某个状态（或某几个状态之一）的行数（模型自己的 status 列）

    收一个元组是为了三个办件：它们要数的是 ADMIN_TODO 那两档。
    """
    if isinstance(status, tuple):
        cond = model.status.in_(status)
    else:
        cond = model.status == status
    return db.query(func.count(model.id)).filter(cond).scalar() or 0
