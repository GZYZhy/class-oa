"""考勤范围只在发起或历史迁移时判定，读取时不再对照当前名单。"""

from ..models import Student, User


def manual_scope(scope: str, total: int) -> str:
    value = (scope or "").strip()
    if value == "全班":
        return "全班"
    if value in ("团员", "共青团员"):
        return "团员"
    if value == "班委":
        return "班委"
    return f"{total}人"


def scope_label_for_remaining(remaining_count: int) -> str:
    """有人被事后移出范围后的标准标签

    范围集合已经不再是发起时那一批人，不能再叫「全班 / 团员 / 班委」，
    直接报剩余人数；两个模块（点名与签到）共用这一条口径。
    """
    return f"{remaining_count}人"


def target_scope(db, numbers) -> str:
    selected = set(numbers)
    roster = db.query(Student.student_no, Student.political_status).all()
    if selected and selected == {no for no, _ in roster}:
        return "全班"
    league = {no for no, status in roster if status == "共青团员"}
    if selected and selected == league:
        return "团员"
    committee = {
        no
        for (no,) in db.query(User.student_no)
        .join(Student, Student.student_no == User.student_no)
        .filter(User.role.in_(("committee", "admin")), User.is_external.is_(False))
        .all()
    }
    if selected and selected == committee:
        return "班委"
    return f"{len(selected)}人"
