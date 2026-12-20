"""管理员办件归档：一人一申请一行，附件与表格按包内路径对应。"""

import json
import re
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import select

from ..models import (
    Student,
    ChangeRequest,
    LeaveRequest,
    EvPassRequest,
    CertificateRequest,
    SubmissionRequest,
    ExportRequest,
    Feedback,
)
from ..models.archive_view_request import ArchiveViewRequest
from ..models.sign_photo_request import SignPhotoRequest
from .list_filters import created_between, keyword_like
from .pdf_watermark_service import (
    TOKEN_SOURCE_EV_APPLY,
    TOKEN_SOURCE_EV_PROMISE,
    add_invisible_watermark,
    make_watermark_token,
)
from .review_flow import ADMIN_TODO, CLOSED, STATUS_APPROVED, STATUS_LABELS

KINDS = {
    "change": ("信息修改申请", ChangeRequest),
    "leave": ("请假申请", LeaveRequest),
    "evpass": ("电动车通行证补办", EvPassRequest),
    "certificate": ("证明开具", CertificateRequest),
    "submission": ("报送盖章", SubmissionRequest),
    "signphoto": ("签字图查看申请", SignPhotoRequest),
    "archive": ("完整档案查看申请", ArchiveViewRequest),
    "export": ("学生信息导出申请", ExportRequest),
    "feedback": ("意见反馈", Feedback),
}
FIELDS = {
    "leave": [
        ("batch_no", "批次编号"),
        ("proxy_by_no", "代提人学号"),
        ("proxy_by_name", "代提人姓名"),
        ("leave_type", "请假类型"),
        ("start_at", "请假开始"),
        ("end_at", "请假结束"),
        ("reason", "请假事由"),
        ("travel_mode", "出行方式"),
        ("travel_detail", "行程"),
        ("destination", "去向地址"),
        ("destination_phone", "去向联系电话"),
        ("advisor_opinion", "班导师意见"),
        ("advisor_sign_name", "班导师签字人"),
        ("college_opinion", "学院意见"),
        ("college_sign_name", "学院签字人"),
    ],
    "evpass": [
        ("brand", "车辆品牌"),
        ("plate_number", "车牌号"),
        ("sign_name", "经办班委签字人"),
    ],
    "certificate": [
        ("title", "证明标题"),
        ("recipient", "收文单位"),
        ("content", "申请正文"),
        ("extra_request", "其他要求"),
    ],
    "submission": [("title", "报送事项"), ("recipient", "报送单位"),
                   ("content", "描述与要求"), ("extra_request", "备注")],
    "change": [("changes", "申请修改内容")],
    "export": [
        ("export_type", "导出类型"),
        ("scope_type", "导出范围"),
        ("scope_param", "范围条件"),
        ("fields", "所选字段"),
        ("pdf_sections", "PDF包含内容"),
        ("reason", "申请事由"),
        ("error_msg", "生成错误"),
    ],
    "signphoto": [("student_no", "被查看学生学号"), ("student_name", "被查看学生姓名")],
    "archive": [("student_no", "被查看学生学号"), ("student_name", "被查看学生姓名")],
    "feedback": [
        ("title", "反馈标题"),
        ("content", "反馈内容"),
        ("reply_content", "回复内容"),
        ("reply_no", "回复人学号"),
        ("reply_name", "回复人姓名"),
        ("reply_at", "回复时间"),
    ],
}


def select_rows(db, kind, status=None, keyword=None, start=None, end=None):
    model = KINDS[kind][1]
    query = db.query(model)
    if status:
        states = (
            ADMIN_TODO
            if status == "open"
            else CLOSED
            if status == "closed"
            else (status,)
        )
        query = query.filter(model.status.in_(states))
    query = created_between(query, model.created_at, start, end)
    if kind == "leave":
        # 与审核页完全相同：命中某位成员时保留符合状态、日期的整批。
        # 那个函数按 id 倒序返回（审核页要新的在前），导出这里统一再排一次
        from ..api.leaves import _rows_of_matched_batches

        rows = _rows_of_matched_batches(db, query, keyword)
        rows.sort(key=lambda row: row.id)
        return rows
    if kind in ("certificate", "submission", "evpass"):
        match = keyword_like(keyword, Student.name, Student.student_no)
        if match is not None:
            query = query.filter(model.student_id.in_(select(Student.id).where(match)))
    else:
        prefix = "applicant" if kind in ("signphoto", "archive") else "student"
        match = keyword_like(
            keyword, getattr(model, prefix + "_name"), getattr(model, prefix + "_no")
        )
        if match is not None:
            query = query.filter(match)
    # 按申请编号升序：归档表是拿去核对/打印的，从 1 号往后排才对得上
    return query.order_by(model.id.asc()).all()


def part(value):
    return (
        re.sub(r'[\x00-\x1f/\\:*?"<>|]', "_", str(value or "")).strip(". ")[:90]
        or "未命名"
    )


def json_value(raw, default):
    try:
        value = json.loads(raw or "")
        return value if isinstance(value, type(default)) else default
    except (ValueError, TypeError):
        return default


def attachment_specs(kind, row):
    from .scan_original_service import original_info
    items = _attachment_specs(kind, row)
    originals = []
    for group, directory, stored, name in items:
        info = original_info(directory, stored)
        if info:
            originals.append((group, directory, info["file"], info["name"]))
    return items + originals


def _attachment_specs(kind, row):
    """仅归档此申请的提交材料和已上传成品，不读取授权对象的照片或档案。"""
    if kind == "leave":
        from ..api.leaves import LEAVE_DIR

        return (
            [("申请材料", LEAVE_DIR, row.proof_file, row.proof_original_name)]
            if row.proof_file
            else []
        )
    if kind == "evpass":
        from ..api.ev_passes import EV_PASS_DIR

        return (
            [("申请材料", EV_PASS_DIR, row.license_file, row.license_original_name)]
            if row.license_file
            else []
        )
    if kind in ("certificate", "submission"):
        from ..api.certificates import ATTACH_DIR, RESULT_DIR, _load_results

        return [
            ("申请材料", ATTACH_DIR, f.get("file"), f.get("name"))
            for f in json_value(row.attachments, [])
        ] + [
            ("办理成品", RESULT_DIR, f.get("file"), f.get("name"))
            for f in _load_results(row)
        ]
    if kind == "feedback":
        from ..api.feedback import FEEDBACK_DIR

        return [
            ("申请材料", FEEDBACK_DIR, f.get("file"), f.get("name"))
            for f in json_value(row.attachments, [])
        ]
    if kind == "change":
        from .student_photo_service import PHOTO_DIR

        photo = json_value(row.changes, {}).get("id_photo")
        return (
            [("申请材料", PHOTO_DIR, photo, "申请照片" + Path(photo).suffix)]
            if photo
            else []
        )
    return []


def generated_specs(kind, db, row, student, operator_no):
    """即时生成的成品文档（返回 [(分类, 文件名, 二进制)]）

    请假审批表、电动车申请表与承诺书**不落盘**，都是按记录现生成 PDF 的
    （见 utils/leave_pdf.py、utils/ev_pass_pdf.py）。所以导出时得自己调一次，
    否则「办理成品」这一栏对这两类办件永远是空的 —— 用户看到的就是
    「明明有表却说没有成品」。

    只给**已通过**的记录生成：待受理/已驳回时那张表上的意见和签字都还没定，
    当成品归档会误导人。水印按下载口径盖（谁导出、哪一份），失败不阻断归档。
    """
    if row.status != STATUS_APPROVED or not student:
        return []
    if kind == "leave":
        from ..api.leaves import _build_leave_pdf

        day = (row.created_at or datetime.now()).strftime("%Y%m%d")
        return [("办理成品", f"{student.name}_请假审批表_{day}.pdf",
                 _build_leave_pdf(db, row, operator_no))]
    if kind == "evpass":
        from ..api.ev_passes import EV_PASS_DIR
        from ..services.material_check_service import (
            build_ev_pass_form_pdf, build_ev_promise_pdf,
        )
        from ..services.student_photo_service import sign_photo_path

        committee_sign = (
            EV_PASS_DIR / Path(row.sign_file).name if row.sign_file else None
        )
        forms = [
            ("办理成品",
             f"{student.name}_电动车申请表_{_day(row)}.pdf",
             build_ev_pass_form_pdf(student, row, db=db, committee_sign=committee_sign),
             TOKEN_SOURCE_EV_APPLY),
            ("办理成品",
             f"{student.name}_电动车承诺书_{_day(row)}.pdf",
             build_ev_promise_pdf(student, row, db=db, applicant_sign=sign_photo_path(student)),
             TOKEN_SOURCE_EV_PROMISE),
        ]
        stamped = []
        for category, name, content, source in forms:
            try:
                token = make_watermark_token(row.id, operator_no, source=source)
                content = add_invisible_watermark(content, token)
            except Exception as exc:  # noqa: BLE001 —— 打水印失败不该让归档空手
                print(f"[办件导出] 下水印失败（不影响导出）：{exc}", flush=True)
            stamped.append((category, name, content))
        return stamped
    return []


def _day(row):
    """文件名里的日期取申请当天，和下载接口的口径一致"""
    return (row.created_at or datetime.now()).strftime("%Y%m%d")


def text(value):
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return re.sub(
        r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value if value is not None else "")
    )


def field_value(row, key):
    value = getattr(row, key, "")
    if key == "changes":
        from ..utils.student_fields import field_label

        changes = json_value(value, {})
        # 原值没有历史快照；不能用现档案伪装申请当时的原值。
        return "\n".join(
            f"{field_label(k)}：{'见申请材料' if k == 'id_photo' else v}"
            for k, v in changes.items()
        )
    labels = {
        "excel_list": "名单 Excel",
        "pdf_individual": "个人信息表 PDF",
        "photo_zip": "照片打包",
        "all": "全部",
        "filtered": "筛选范围",
        "selected": "指定学生",
        "id_range": "学号范围",
    }
    if key in ("fields", "pdf_sections"):
        from ..utils.student_fields import field_label
        from ..api.exports import PDF_SECTIONS

        return "、".join(
            PDF_SECTIONS.get(item, field_label(item)) for item in json_value(value, [])
        )
    if key == "scope_param":
        return json.dumps(json_value(value, {}), ensure_ascii=False, indent=2)
    if key in ("export_type", "scope_type"):
        return labels.get(value, value)
    return value


def generate(db, kind, rows, include_files, operator_no=""):
    """返回临时目录与文件，调用方负责响应完成或异常时清理。

    *operator_no* 是导出者的学号，只用来给即时生成的 PDF 盖溯源水印。
    """
    directory = TemporaryDirectory(prefix="class-oa-dockets-")
    try:
        label = KINDS[kind][0]
        wb = Workbook()
        sheet = wb.active
        sheet.title = "办件记录"
        common = [
            "申请编号",
            "申请人姓名",
            "申请人学号",
            "提交时间",
            "状态",
            "处理人姓名",
            "处理人学号",
            "处理时间",
            "驳回理由",
            "补正理由",
        ]
        sheet.append(
            common + [label for _, label in FIELDS[kind]] + ["申请材料", "办理成品"]
        )
        students = {
            s.id: s
            for s in db.query(Student)
            .filter(Student.id.in_({r.student_id for r in rows}))
            .all()
        }
        entries, missing = [], 0
        for row_index, row in enumerate(rows, start=2):
            student = students.get(row.student_id)
            if kind in ("signphoto", "archive"):
                name, no = row.applicant_name, row.applicant_no
            else:
                name = getattr(row, "student_name", None) or (
                    student.name if student else ""
                )
                no = getattr(row, "student_no", None) or (
                    student.student_no if student else ""
                )
            files = {"申请材料": [], "办理成品": []}
            for index, (category, root, stored, original) in enumerate(
                attachment_specs(kind, row), 1
            ):
                stored = str(stored or "")
                original = original or Path(stored).name
                path = Path(root) / stored
                # 只接受该存储目录中的单个文件；不跟随指向目录外的符号链接。
                valid = bool(
                    stored
                    and Path(stored).name == stored
                    and path.resolve().parent == Path(root).resolve()
                    and path.is_file()
                )
                relative = f"附件/申请{row.id}_{part(no)}_{part(name)}/{category}/{index:02d}_{part(original)}"
                if not valid:
                    files[category].append(f"文件缺失：{original}")
                    missing += 1
                elif include_files:
                    files[category].append(relative)
                    if kind in ("certificate", "submission") and category == "办理成品" and path.suffix.lower() == ".pdf":
                        from .document_result_check_service import checked_result_pdf
                        content = checked_result_pdf(db, row, {"file": stored, "name": original}, path)
                        entries.append((relative, content))
                    else:
                        entries.append((relative, path))
                else:
                    files[category].append(str(original))
            # 即时生成的成品（请假审批表、电动车申请表与承诺书）
            for index, (category, filename, content) in enumerate(
                generated_specs(kind, db, row, student, operator_no), 1
            ):
                relative = (
                    f"附件/申请{row.id}_{part(no)}_{part(name)}/"
                    f"{category}/生成{index:02d}_{part(filename)}"
                )
                if include_files:
                    files[category].append(relative)
                    entries.append((relative, content))
                else:
                    files[category].append(filename)

            states = dict(
                STATUS_LABELS,
                generated="已生成",
                failed="生成失败",
                unread="未读",
                read="已读",
                replied="已回复",
            )
            if kind not in ("leave", "certificate", "submission", "evpass"):
                states["pending"] = "待审核"
            values = [
                row.id,
                name,
                no,
                row.created_at,
                states.get(row.status, row.status),
                getattr(row, "reviewer_name", ""),
                getattr(row, "reviewer_no", ""),
                getattr(row, "reviewed_at", None),
                getattr(row, "reject_reason", None)
                or (
                    getattr(row, "reason", "")
                    if kind in ("change", "signphoto", "archive")
                    else ""
                ),
                getattr(row, "correction_reason", ""),
            ]
            values += [field_value(row, key) for key, _ in FIELDS[kind]] + [
                "\n".join(files["申请材料"]),
                "\n".join(files["办理成品"]),
            ]
            # 显式字符串单元格，学号前导零不丢失，也不会执行用户内容中的公式。
            sheet.append([text(value) for value in values])
            for cell in sheet[row_index]:
                cell.data_type = "s"
                cell.alignment = Alignment(
                    horizontal="center", vertical="center", wrap_text=True
                )
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="6258C9")
            cell.alignment = Alignment(
                horizontal="center", vertical="center", wrap_text=True
            )
        for col in sheet.columns:
            sheet.column_dimensions[col[0].column_letter].width = min(
                48, max(16, len(str(col[0].value)) * 2 + 4)
            )
        xlsx = Path(directory.name) / f"{label}.xlsx"
        wb.save(xlsx)
        result = xlsx
        if entries:
            result = Path(directory.name) / f"{label}.zip"
            with ZipFile(result, "w", ZIP_DEFLATED) as bundle:
                bundle.write(xlsx, xlsx.name)
                for arc, item in entries:
                    # 盘上文件走 write，即时生成的 PDF 是内存里的 bytes
                    if isinstance(item, (bytes, bytearray)):
                        bundle.writestr(arc, item)
                    else:
                        bundle.write(item, arc)
        return directory, result, len(entries), missing
    except BaseException:
        directory.cleanup()
        raise
