"""办件成品的校验码与版本快照

三类办件成品不像选票那样落盘不变，而是按库里当前数据现生成：补签字、补意见、
换签字图之后，同一张单子再生成出来就是另一份内容。直接拿当前内容算码的话，旧纸上
的码在补签那一刻就会失效；这里改为把「内容版本摘要」编进码里：

    make_check_code(kind, 单据 id, 内容版本摘要, 单据创建时间)

- 校验位用单据创建时间 + 码里自带的版本号算，HMAC 只证明「这串码是本实例给这张
  单据的这个版本签发的」。补签字后当前版本变了，但旧码仍能验真 —— 新旧码都认可；
- 查询时再拿码里的版本号与当前内容重算的版本号比较，不相等就提示「已过时」。

版本表（material_versions）只存一份很小的字段快照，不存签字图也不存 PDF：需要看
材料时按当前内容现画。旧码查到时用旧快照和当前快照做差异，列出改了什么。
上传的证明、报送成品由 document_result_check_service 记录逐文件标识与摘要，
核对时读取同一份原件；文件移除后不以另一份成品代替。
"""
import hashlib
import json
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen.canvas import Canvas

from ..config import settings
from ..utils.pdf_kit import _font
from ..utils.pdf_overlay import merge_overlay, open_pdf_for_overlay, write_pdf
from .ballot_pdf_service import make_check_code

KIND_LEAVE_FORM = "leave_form"
KIND_EV_PASS_FORM = "ev_pass_form"
KIND_EV_PROMISE = "ev_promise"
KIND_CERTIFICATE_RESULT = "certificate_result"
KIND_SUBMISSION_RESULT = "submission_result"
UPLOADED_RESULT_KINDS = frozenset({KIND_CERTIFICATE_RESULT, KIND_SUBMISSION_RESULT})
ATTENDANCE_CHECK_KINDS = frozenset({"attendance_sheet", "checkin_sheet"})
ADMIN_MATERIAL_CHECK_KINDS = UPLOADED_RESULT_KINDS | ATTENDANCE_CHECK_KINDS
MATERIAL_CHECK_KINDS = frozenset({
    KIND_LEAVE_FORM, KIND_EV_PASS_FORM, KIND_EV_PROMISE,
    *ADMIN_MATERIAL_CHECK_KINDS,
})

# 码里第二个 5 位字段是 5 个 Base32 字符，正好 25 bit
_REVISION_MASK = (1 << 25) - 1


def _text(value) -> str:
    return "" if value is None else str(value)


def _when(value) -> str:
    return value.isoformat() if hasattr(value, "isoformat") else _text(value)


def _file_digest(path: Path | None) -> str:
    """签字图的内容摘要：图被换掉、删掉都会改变版本（读不到按空处理）"""
    if not path:
        return ""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


def _info_digest(*parts) -> str:
    raw = "\x1f".join(_text(part) for part in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def snapshot_revision(snapshot: dict) -> int:
    """整份快照的 25 bit 版本摘要，与校验码里的版本号一致"""
    raw = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(raw.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") & _REVISION_MASK


def material_version_and_code(kind: str, record_id: int, created_at, snapshot: dict) -> tuple[int, str]:
    version = snapshot_revision(snapshot)
    return version, make_check_code(kind, record_id, version, created_at)


def leave_form_snapshot(
    student, leave, *, applicant_sign: Path | None = None,
    advisor_sign: Path | None = None, college_sign: Path | None = None,
) -> dict:
    """请假审批表的内容快照（只存文字/摘要，不存签字图）"""
    return {
        "schema": 1,
        "info_digest": _info_digest(
            settings.school, settings.college,
            getattr(student, "name", ""), getattr(student, "gender", ""),
            getattr(student, "class_name", ""), getattr(student, "student_no", ""),
            getattr(student, "phone", ""), getattr(student, "email", ""),
            getattr(student, "id_card", ""), getattr(student, "qq", ""),
            getattr(student, "family_address", ""), getattr(student, "family_phone", ""),
            getattr(leave, "leave_type", ""), _when(getattr(leave, "start_at", None)),
            _when(getattr(leave, "end_at", None)), getattr(leave, "reason", ""),
            getattr(leave, "travel_mode", ""), getattr(leave, "travel_detail", ""),
            getattr(leave, "destination", ""), getattr(leave, "destination_phone", ""),
            _when(getattr(leave, "reviewed_at", None)),
        ),
        "advisor_opinion": getattr(leave, "advisor_opinion", "") or "",
        "advisor_sign_name": getattr(leave, "advisor_sign_name", "") or "",
        "advisor_sign_no": getattr(leave, "advisor_sign_no", "") or "",
        "advisor_sign_digest": _file_digest(advisor_sign),
        "college_opinion": getattr(leave, "college_opinion", "") or "",
        "college_sign_name": getattr(leave, "college_sign_name", "") or "",
        "college_sign_no": getattr(leave, "college_sign_no", "") or "",
        "college_sign_digest": _file_digest(college_sign),
        "applicant_sign_digest": _file_digest(applicant_sign),
    }


def ev_pass_form_snapshot(
    student, req, *, committee_sign: Path | None = None,
) -> dict:
    """电动车通行证申请表的内容快照"""
    return {
        "schema": 1,
        "info_digest": _info_digest(
            settings.school, settings.college, settings.ev_pass_grade,
            settings.ev_pass_graduation, settings.ev_pass_address,
            getattr(student, "name", ""), getattr(student, "student_no", ""),
            getattr(student, "phone", ""), getattr(student, "class_name", ""),
            getattr(req, "brand", ""), getattr(req, "plate_number", ""),
            _when(getattr(req, "created_at", None)),
        ),
        "committee_sign_name": getattr(req, "sign_name", "") or "",
        "committee_sign_no": getattr(req, "sign_no", "") or "",
        "committee_sign_digest": _file_digest(committee_sign),
    }


def ev_promise_snapshot(
    student, req, *, applicant_sign: Path | None = None,
) -> dict:
    """电动车使用承诺书的内容快照"""
    major = settings.major or getattr(student, "major", "") or ""
    return {
        "schema": 1,
        "info_digest": _info_digest(
            settings.school, settings.college, major,
            getattr(student, "name", ""), getattr(student, "student_no", ""),
            getattr(student, "class_name", ""),
            _when(getattr(req, "created_at", None)),
        ),
        "applicant_sign_digest": _file_digest(applicant_sign),
    }


def _created_at(record):
    return getattr(record, "created_at", None)


def _state(kind: str, record, snapshot: dict) -> tuple[int, str]:
    return material_version_and_code(kind, record.id, _created_at(record), snapshot)


def leave_form_revision(student, leave, **kwargs) -> int:
    return snapshot_revision(leave_form_snapshot(student, leave, **kwargs))


def ev_pass_form_revision(student, req, **kwargs) -> int:
    return snapshot_revision(ev_pass_form_snapshot(student, req, **kwargs))


def ev_promise_revision(student, req, **kwargs) -> int:
    return snapshot_revision(ev_promise_snapshot(student, req, **kwargs))


def leave_form_check_code(student, leave, **kwargs) -> str:
    return _state(KIND_LEAVE_FORM, leave, leave_form_snapshot(student, leave, **kwargs))[1]


def ev_pass_form_check_code(student, req, **kwargs) -> str:
    return _state(KIND_EV_PASS_FORM, req, ev_pass_form_snapshot(student, req, **kwargs))[1]


def ev_promise_check_code(student, req, **kwargs) -> str:
    return _state(KIND_EV_PROMISE, req, ev_promise_snapshot(student, req, **kwargs))[1]


# ---------- 版本表 ----------

def remember_material_snapshot(
    db, kind: str, record_id: int, version: int, snapshot: dict,
) -> None:
    """首次生成某个版本时记下快照；只 add 不 commit，跟随调用方事务"""
    from ..models import MaterialVersion

    exists = (
        db.query(MaterialVersion.id)
        .filter(
            MaterialVersion.kind == kind,
            MaterialVersion.record_id == record_id,
            MaterialVersion.version == version,
        )
        .first()
    )
    if exists:
        return
    db.add(MaterialVersion(
        kind=kind,
        record_id=record_id,
        version=version,
        snapshot=json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
    ))


def load_material_snapshot(db, kind: str, record_id: int, version: int) -> dict | None:
    from ..models import MaterialVersion

    row = (
        db.query(MaterialVersion)
        .filter(
            MaterialVersion.kind == kind,
            MaterialVersion.record_id == record_id,
            MaterialVersion.version == version,
        )
        .first()
    )
    if row is None:
        return None
    try:
        data = json.loads(row.snapshot)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def delete_material_versions(db, kind: str, record_ids: list[int] | int) -> None:
    from ..models import MaterialVersion

    ids = [record_ids] if isinstance(record_ids, int) else list(record_ids)
    if not ids:
        return
    db.query(MaterialVersion).filter(
        MaterialVersion.kind == kind, MaterialVersion.record_id.in_(ids)
    ).delete(synchronize_session=False)


# ---------- 新旧版本差异 ----------

def _opinion_change(label: str, old: str, new: str) -> str | None:
    if old == new:
        return None
    return f"{label}：{old or '无'} → {new or '无'}"


def _sign_change(
    label: str, old_name: str, old_digest: str, new_name: str, new_digest: str,
) -> str | None:
    old_has, new_has = bool(old_name or old_digest), bool(new_name or new_digest)
    if not old_has and not new_has:
        return None
    if not old_has and new_has:
        return f"补签{label}：{new_name}" if new_name else f"补签{label}"
    if old_has and not new_has:
        return f"{label}已移除"
    if old_name != new_name:
        return f"更换{label}：{old_name or '无'} → {new_name or '无'}"
    if old_digest != new_digest:
        return f"{label}图有更新"
    return None


def _applicant_sign_change(old_digest: str, new_digest: str) -> str | None:
    if old_digest == new_digest:
        return None
    if not old_digest and new_digest:
        return "补上学生签字图"
    if old_digest and not new_digest:
        return "学生签字图已移除"
    return "学生签字图有更新"


def diff_material_snapshots(kind: str, old: dict | None, current: dict | None) -> list[str]:
    """比较两个版本快照，返回一行一条的修改摘要"""
    if not isinstance(old, dict) or not isinstance(current, dict):
        return []
    changes: list[str] = []

    def add(line: str | None) -> None:
        if line and line not in changes:
            changes.append(line)

    if kind == KIND_LEAVE_FORM:
        add(_opinion_change(
            "班导师意见", old.get("advisor_opinion", ""), current.get("advisor_opinion", ""),
        ))
        add(_sign_change(
            "班导师签字",
            old.get("advisor_sign_name", ""), old.get("advisor_sign_digest", ""),
            current.get("advisor_sign_name", ""), current.get("advisor_sign_digest", ""),
        ))
        add(_opinion_change(
            "学院意见", old.get("college_opinion", ""), current.get("college_opinion", ""),
        ))
        add(_sign_change(
            "辅导员签字",
            old.get("college_sign_name", ""), old.get("college_sign_digest", ""),
            current.get("college_sign_name", ""), current.get("college_sign_digest", ""),
        ))
        add(_applicant_sign_change(
            old.get("applicant_sign_digest", ""), current.get("applicant_sign_digest", ""),
        ))
    elif kind == KIND_EV_PASS_FORM:
        add(_sign_change(
            "经办班委签字",
            old.get("committee_sign_name", ""), old.get("committee_sign_digest", ""),
            current.get("committee_sign_name", ""), current.get("committee_sign_digest", ""),
        ))
    elif kind == KIND_EV_PROMISE:
        add(_applicant_sign_change(
            old.get("applicant_sign_digest", ""), current.get("applicant_sign_digest", ""),
        ))

    if old.get("info_digest") != current.get("info_digest"):
        add("申请信息有更新")
    return changes


# ---------- 现画 PDF（不存 PDF / 签字图）----------

def build_leave_form_pdf(student, leave, *, db=None, **kwargs) -> bytes:
    """生成带校验码的请假审批表；传 db 时顺手把当前版本快照记入版本表"""
    from ..utils.leave_pdf import generate_leave_pdf

    snapshot = leave_form_snapshot(student, leave, **kwargs)
    version, code = _state(KIND_LEAVE_FORM, leave, snapshot)
    if db is not None:
        remember_material_snapshot(db, KIND_LEAVE_FORM, leave.id, version, snapshot)
    return generate_leave_pdf(student, leave, check_code=code, **kwargs)


def build_ev_pass_form_pdf(student, req, *, db=None, **kwargs) -> bytes:
    """生成带校验码的电动车申请表；传 db 时顺手记版本快照"""
    from ..utils.ev_pass_pdf import generate_pass_pdf

    snapshot = ev_pass_form_snapshot(student, req, **kwargs)
    version, code = _state(KIND_EV_PASS_FORM, req, snapshot)
    if db is not None:
        remember_material_snapshot(db, KIND_EV_PASS_FORM, req.id, version, snapshot)
    return generate_pass_pdf(student, req, check_code=code, **kwargs)


def build_ev_promise_pdf(student, req, *, db=None, **kwargs) -> bytes:
    """生成带校验码的电动车承诺书；传 db 时顺手记版本快照"""
    from ..utils.ev_pass_pdf import generate_promise_pdf

    snapshot = ev_promise_snapshot(student, req, **kwargs)
    version, code = _state(KIND_EV_PROMISE, req, snapshot)
    if db is not None:
        remember_material_snapshot(db, KIND_EV_PROMISE, req.id, version, snapshot)
    return generate_promise_pdf(student, req, check_code=code, **kwargs)


def mark_pdf_revoked(pdf_bytes: bytes) -> bytes:
    """给校验码核对用的副本盖半透明斜章，使用可在浏览器显示的嵌入字体。"""
    def draw(canvas: Canvas, width: float, height: float) -> None:
        font = _font()
        size = min(width, height) * 0.22
        ascent, descent = pdfmetrics.getAscentDescent(font, size)
        canvas.translate(width / 2, height / 2)
        canvas.rotate(35)
        canvas.setFont(font, size)
        canvas.setFillColorRGB(0.86, 0.15, 0.15, alpha=0.22)
        canvas.drawCentredString(0, -(ascent + descent) / 2, "已撤销")

    writer = open_pdf_for_overlay(pdf_bytes)
    writer.pdf_header = max(writer.pdf_header.strip(), "%PDF-1.4")
    merge_overlay(writer.pages, draw)
    return write_pdf(writer)
