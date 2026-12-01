"""操作日志服务

只记「内容变更」类操作（发布/修改/删除文件与通知、改学生信息、审核、重置密码、
改角色、冻结账号）以及考勤类动作（点名）—— 后者虽然不改数据，
但它是有人主动做出的动作、且有留痕价值。

不记查询，也不记登录：免得日志被浏览量和高频事件淹没。
**登录，以及本人对密码、令牌、通行密钥、二次验证的设置动作，记在另一张表
account_events**（见 models/account_event.py），由「按账号查日志」按 7 天窗口
单独展示。两张表各管一类，不合并。

还有第三张记录表 file_access_logs（谁看了/下载了哪个公开文件），写入在
api/announcements.py —— 它**有保留期**（见下面 FILE_ACCESS_KEEP_DAYS 一段），
那张表的清理逻辑放在本模块，因为「留多久」是记录本身的属性，不该散在接口里。
"""

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from ..models import AccountEvent, FileAccessLog, OperationLog, User
from .user_service import account_name

# 「按账号查日志」里登录/改密事件的展示窗口，以及 account_events() 的默认页大小。
# 窗口是查的时候限的，不是往里写的时候限的（account_events 只增不删）。
#
# LIMIT 这名字是历史遗留：加分页之前它是「最多展示 200 条」的硬上限，现在是默认
# page_size —— 管理员那边（api/admin.py）不传分页参数，拿到的仍是「窗口内最多
# 200 条」；「我的日志」（api/auth.py）显式传 20 并翻页。改这个值会同时影响两边。
ACCOUNT_EVENT_DAYS = 7
ACCOUNT_EVENT_LIMIT = 200

# 文件访问记录的保留期（天）。与上面那个「展示窗口」是两码事：
# ACCOUNT_EVENT_DAYS 是只过滤不删（account_events 只增不删），
# 而这里**超过就真删**。
#
# 180 天：这条链路不只是「谁看了公告」，还是**水印的验真凭据** —— 材料类
# （证明成品与依据、请假证明、行驶证、收集附件、备注附件）按设计不留别的痕迹，
# 水印上的「谁、何时」要靠这张表来对。留一个月的话，30 天前外流的文件就只剩
# 水印这一句孤证，核不了真假。一个学期 180 天，正好覆盖「期末才发现外流」的窗口。
FILE_ACCESS_KEEP_DAYS = 180


def display_name(db: Session, user: User) -> str:
    """取当前用户的展示名（域外账号用自定义展示名，学生账号查学生表），取不到就退回登录名"""
    return account_name(db, user)


def account_operations(db: Session, student_no: str, page: int = 1, page_size: int = 20):
    """某个账号**作为操作人**留下的操作日志，分页。返回 (总数, 当前页条目)。

    operator_no 是精确匹配。admin 的 /logs?operator= 走的是 LIKE %x%，
    拿 2026012 去查会把 20260123、20260124 一起带出来，那种模糊匹配
    不能用来「看某个账号」。
    """
    query = db.query(OperationLog).filter(OperationLog.operator_no == student_no)
    total = query.count()
    items = (
        query.order_by(OperationLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return total, items


def account_events(
    db: Session,
    student_no: str,
    page: int = 1,
    page_size: int = ACCOUNT_EVENT_LIMIT,
):
    """某个账号最近 ACCOUNT_EVENT_DAYS 天的登录 / 自行改密事件，分页。

    返回 (窗口内总数, 当前页条目, 窗口左端)。总数是**窗口内的**总数，
    可能大于本页条数，调用方据此决定分页器或「只列了最近 N 条」的提示。

    page_size 的默认值特地取 ACCOUNT_EVENT_LIMIT 而不是 20：admin.py 的
    「账号管理 → 查日志」不传分页参数，靠这个默认值拿到的仍是「窗口内最多
    200 条」，与加分页之前**逐字一致**；只有「我的日志」（api/auth.py）
    显式传 page_size，才走真正的翻页。
    """
    since = datetime.now() - timedelta(days=ACCOUNT_EVENT_DAYS)
    query = db.query(AccountEvent).filter(
        AccountEvent.student_no == student_no,
        # created_at 是 Python 端写入的北京时间，这里也用 datetime.now()，
        # 两边同源才比得了（SQLite 的 CURRENT_TIMESTAMP 是 UTC，混用就会错 8 小时）
        AccountEvent.created_at >= since,
    )
    total = query.count()
    items = (
        # 按 created_at 倒序而不是 id 倒序：窗口本来就是拿 created_at 划的，
        # 排序用同一个字段才自洽。id 倒序只在「写入顺序 = 时间顺序」时等价
        query.order_by(AccountEvent.created_at.desc(), AccountEvent.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return total, items, since


def log_operation(
    db: Session, user: User, action: str, target: str = "", detail: str = "",
    ip: str | None = None,
    target_student_nos: list[str] | None = None,
) -> None:
    """记一条操作日志

    只 add 不 commit：调用方把日志和业务改动一起提交，避免出现「记了日志但数据没改」。

    操作对象是**某个账号**时（重置密码、改角色、冻结、改学生信息、审批申请……），
    target 一律写成 f"{学号} {姓名}"，两者之间一个空格。账号日志里的「被操作记录」
    就是按这个格式反查的（见 api/admin.py 的 user_logs），少写学号或漏掉那个空格，
    这条记录在对方的「被操作记录」里就查不到。此处不代拼，因为「姓名」各调用点
    的取法不同（学生查学生表、域外账号取 display_name）。

    批量操作时（如导出学生信息，一次涉及 N 人），通过 target_student_nos 传入
    全部学号列表，写入 target_student_nos 字段（JSON 数组）。被操作记录反查时
    会同时匹配 target 和 target_student_nos 两个字段。

    用访问令牌（PAT）发起的那次调用，操作人照样是这个账号（student_no 一样、
    一样出现在他本人的「我的日志」里），只在 detail 前面多一句
    「（经由访问令牌）」，好让管理员把「本人点出来的」和「脚本干的」分开看。
    """
    import json

    # 令牌代做的操作打个标记。标记加在这里而不是散到各个调用点，是为了让
    # 「谁调的都记一条」这件事保持只有一处实现 —— 调用方一行都不用改。
    # 放**前缀**而不是后缀：detail 下面会被截断到 500 字，追加在后面可能正好被切掉
    if getattr(user, "via_pat", False):
        detail = "（经由访问令牌）" + (detail or "")

    nos_json = ""
    if target_student_nos:
        nos_json = json.dumps(target_student_nos, ensure_ascii=False)

    db.add(
        OperationLog(
            operator_no=user.student_no,
            operator_name=display_name(db, user),
            action=action,
            target=target[:200] if target else None,
            # 截断避免超长内容把日志列表撑坏（如整段备注）
            detail=detail[:500] if detail else None,
            ip=ip,
            target_student_nos=nos_json,
        )
    )


def log_file_access(
    db: Session, *,
    source: str, file_id: int, user_no: str, user_name: str = "",
    file_title: str = "", action: str = "download", ip: str | None = None,
) -> None:
    """记一条材料类的下发行（水印的验真凭据）

    只 add，**不 commit**：这些下载接口往往还要 settle_topic、改计数，由调用方
    在自己的 commit 里一起提交，别在这里替它决定事务边界。

    `source` 用溯源页那套长名（certificate / leave_proof / evpass_license /
    collection / student_remark），要和水印令牌里的短码（crt / lep / evl / col /
    sra）分开：前者给人看和查询，后者每页要写 12 次，只能短。

    顺手清一次过期记录：这张表没有定时任务，靠「每写一条就清一次」维持。
    """
    db.add(FileAccessLog(
        user_no=user_no,
        user_name=user_name,
        source=source,
        file_id=file_id,
        file_title=(file_title or "")[:200],
        action=action,
        ip=ip,
    ))
    purge_file_access_logs(db)


def log_user_file_access(
    db: Session, user: User, *,
    source: str, file_id: int, file_title: str = "",
    action: str = "download", ip: str | None = None,
) -> None:
    """同一个动作，取件人是登录账号时的简写（省得每个接口都算一次展示名）"""
    log_file_access(
        db,
        source=source,
        file_id=file_id,
        user_no=user.student_no,
        user_name=account_name(db, user),
        file_title=file_title,
        action=action,
        ip=ip,
    )


# ---------- 文件访问记录的两条归宿 ----------
# 一条记录只有两种消失方式：到点自己过期（purge_file_access_logs），
# 或者它记的那个文件被删了（delete_file_access_logs）。两种都在这儿实现，
# 免得「留多久」「删文件时怎么办」这两个口径散到各个接口里去。

def purge_file_access_logs(db: Session) -> int:
    """删掉超过保留期的文件访问记录，返回删掉的条数

    两个调用点：**每次写入新记录时顺手清一次**（api/announcements.py，那是全项目
    唯一的写入点；来一条新的就清一次旧的，不需要定时任务），以及**服务启动时**
    清一次兜底（main.py，照 purge_ip_bans 的先例）。

    唯独不放进 GET 列表接口：在 GET 里写库、又忘了 commit 就是静默无效，
    这个坑 ban_service.purge_expired 的注释里已经写过一次了。
    """
    deadline = datetime.now() - timedelta(days=FILE_ACCESS_KEEP_DAYS)
    return (
        db.query(FileAccessLog)
        .filter(FileAccessLog.created_at < deadline)
        .delete(synchronize_session=False)
    )


def delete_file_access_logs(db: Session, file_id: int, source: str = "announcement") -> int:
    """删掉某个文件的全部访问记录，返回删掉的条数

    文件公开里的文件被删掉时调（api/announcements.py 的删除接口）：文件都没了，
    「谁看过它」就没人能再点开核对，留着的只是一批 file_id 指向空处的孤儿行。

    只 add/delete 不 commit，由调用方连同业务改动一起提交 —— 与 log_operation 一致。

    file_id **不是外键**，所以不会有级联删除这一说 —— 只能像现在这样由删除接口
    显式调一次。source 必须一起限定：计票报告和选票压缩包的 file_id 是 polls.id，
    和公告 id 各自从 1 编号、必然撞号，只按 id 删会把同时号的投票下载记录一起抹掉。
    这条表的写入点是 api/announcements.py 的 _log_file_access 和 api/polls.py 的
    _log_poll_download，两边都写 source。
    """
    return (
        db.query(FileAccessLog)
        .filter(FileAccessLog.file_id == file_id, FileAccessLog.source == source)
        .delete(synchronize_session=False)
    )
