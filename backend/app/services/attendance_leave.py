"""点名 / 导入 / 补点时，按已批准请假把「无应答」修正成「请假」

为什么要有这一层：前端点名时会先查一次已批准请假，把请假的人直接以 leave
状态提交（见 `utils/roster.js` 的 `splitByLeave`）。但那条路只覆盖「当场点
一次名」：

· 导入考勤（Excel）根本不查请假，请假的人会被记成无应答；
· 补点把整批人重置成无应答时，请假的人也会被一起冲掉；
· 前端拉请假列表失败（网络抖一下）就整份名单都没联动。

所以后端兜一层，让三条写入路径的口径一致。

规则刻意保守：**只改「无应答」**。明确点了「到 / 迟到」的人不动 —— 人确实
来了，一张请假条不该盖过现场事实（销假回来、提前返校都属这种）。
"""

from datetime import datetime

from sqlalchemy.orm import Session

from .checkin_service import approved_leave_nos


def override_absent_with_leave(
    db: Session,
    rows: list[tuple[str, str]],
    moment: datetime | None = None,
) -> tuple[list[tuple[str, str]], list[str]]:
    """把落在已批准请假区间内的「无应答」改写成「请假」

    `rows` 是 `[(学号, 状态)]`，`moment` 是这场考勤的发生时刻（点名用点名时刻、
    导入用场次时间）—— 不能统一用「现在」，补录上周的考勤会按今天的请假算。

    返回 `(修正后的 rows, 被改动的学号)`。没改动时原样返回，调用方可以据此
    决定要不要在日志里提一句。
    """
    if not rows:
        return rows, []
    moment = moment or datetime.now()
    on_leave = approved_leave_nos(db, [no for no, _ in rows], moment)
    if not on_leave:
        return rows, []

    fixed: list[tuple[str, str]] = []
    changed: list[str] = []
    for student_no, status in rows:
        if status == "absent" and student_no in on_leave:
            fixed.append((student_no, "leave"))
            changed.append(student_no)
        else:
            fixed.append((student_no, status))
    return fixed, changed
