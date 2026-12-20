"""上传成品的逐文件校验码；原件不覆盖，预览与下载使用相同的末页码。"""
import hashlib
import logging
from pathlib import Path

from fastapi import HTTPException

from .ballot_pdf_service import check_code_matches
from .material_check_service import (
    KIND_CERTIFICATE_RESULT, KIND_SUBMISSION_RESULT, load_material_snapshot,
    material_version_and_code, remember_material_snapshot,
)
from ..utils.document_result_pdf import stamp_result_check_code

logger = logging.getLogger(__name__)


def result_check_kind(record) -> str:
    return KIND_SUBMISSION_RESULT if record.kind == "submission" else KIND_CERTIFICATE_RESULT


def result_snapshot(item: dict, data: bytes) -> dict:
    return {"schema": 1, "file": item["file"], "name": item.get("name") or item["file"],
            "digest": hashlib.sha256(data).hexdigest()}


def checked_result_pdf(db, record, item: dict, path: Path) -> bytes:
    data = path.read_bytes()
    snapshot = result_snapshot(item, data)
    kind = result_check_kind(record)
    version, code = material_version_and_code(kind, record.id, record.created_at, snapshot)
    try:
        marked = stamp_result_check_code(data, code)
    except Exception:
        # 延续原有下发口径：损坏或加密的旧 PDF 不能因加印校验码而无法领取。
        logger.warning("成品 PDF 无法加印校验码，按原文件下发", exc_info=True)
        return data
    remember_material_snapshot(db, kind, record.id, version, snapshot)
    db.flush()
    return marked


def resolve_result_check_code(db, parsed) -> dict:
    from ..models import CertificateRequest, SubmissionRequest, Student
    from ..api.certificates import RESULT_DIR, _load_results

    kind, record_id, version, _ = parsed
    model = SubmissionRequest if kind == KIND_SUBMISSION_RESULT else CertificateRequest
    record = db.query(model).filter(model.id == record_id).first()
    if record is None:
        raise HTTPException(404, "对应办件记录不存在")
    if not check_code_matches(parsed, record.created_at):
        raise HTTPException(404, "校验码无效")
    old = load_material_snapshot(db, kind, record_id, version)
    if not old or not old.get("file"):
        raise HTTPException(404, "对应成品校验记录不存在")
    student = db.query(Student).filter(Student.id == record.student_id).first()
    if student is None:
        raise HTTPException(404, "申请人信息不存在")
    item = next((item for item in _load_results(record) if item["file"] == old["file"]), None)
    path = RESULT_DIR / Path(old["file"]).name
    current, revision, code = None, None, None
    changes = []
    available = item is not None and path.is_file()
    if available:
        current = result_snapshot(item, path.read_bytes())
        revision, code = material_version_and_code(kind, record_id, record.created_at, current)
        if current["digest"] != old.get("digest"):
            changes.append("该份成品内容有更新")
        if current["name"] != old.get("name"):
            changes.append("该份成品文件名有更新")
    else:
        changes.append("该份成品已移除或文件缺失")
    return {"kind": kind, "record": record, "student": student,
            "version": version, "current_version": revision, "current_code": code,
            "snapshot": current, "changes": changes, "pdf_available": available,
            "result_name": old.get("name") or old["file"],
            "paths": {"result_path": path, "item": item}}
