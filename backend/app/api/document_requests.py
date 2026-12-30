"""证明开具与报送盖章共用的文书办理流程。"""
import io
import json
import os
import uuid
from types import SimpleNamespace
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Path as PathParam,
    Query,
    UploadFile,
)
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..services.scan_original_service import save_original, original_info, original_response, remove_with_original
from ..config import BASE_DIR
from ..utils.attachments import MAX_ATTACHMENT_BYTES
from ..database import get_db
from ..models import Student, User
from ..schemas import (
    CertificateCorrectRequest,
    CertificateRejectRequest,
    CertificateRequestResponse,
    FileHashResponse,
)
from ..services import (
    TOKEN_SOURCE_CERTIFICATE,
    account_name,
    clip,
    log_user_file_access,
    log_operation,
    make_watermark_token,
    notify,
    recipients,
    settle_topic,
)
from ..services.list_filters import created_between, keyword_like
from ..services.review_flow import (
    ADMIN_TODO,
    CLOSED,
    STATUS_CORRECTING,
    STATUS_PENDING,
    STATUS_REVOKED,
    accept,
    correct,
    require_accepted,
    resubmit,
    unaccept,
)
from .deps import (
    admin_required,
    committee_required,
    get_client_ip,
    get_current_user,
    is_admin,
    is_committee,
)
from ..services.document_result_check_service import checked_result_pdf
from ..utils.media_type import guess_media_type
from ..utils.file_digest import ensure_stable_download, file_hash_payload
from ..utils.pdf_download import (
    is_pdf,
    watermark_pdf_bytes,
    watermarked_download_response,
)

def create_document_workflow(model, *, kind="certificate", label="证明开具"):
    """共用文书办件流程；模型按类型隔离，附件与成品按唯一申请编号关联。"""
    RequestModel = model
    api_path = "certificates" if kind == "certificate" else "submissions"
    noun = "证明" if kind == "certificate" else "报送材料"
    title_label = "证明标题" if kind == "certificate" else "报送事项"
    recipient_label = "收文单位" if kind == "certificate" else "报送单位"
    content_label = "证明正文" if kind == "certificate" else "描述与要求"
    extra_label = "其他要求" if kind == "certificate" else "备注"
    ready_verb = "已开好" if kind == "certificate" else "已办好"
    router = APIRouter(prefix=f"/api/{api_path}", tags=[label])

    # 审批权：只有管理员
    APPROVER_ROLES = ["admin"]

    # 附件存放目录。吃环境变量是为了测试能指到临时目录去 —— 不吃的话用例一上传附件
    # 就写进真实数据目录，而且事后没人清得掉（照 PHOTO_DIR / LEAVE_DIR 的先例）
    ATTACH_DIR = Path(os.environ.get("CERT_ATTACH_DIR") or BASE_DIR / "data" / "certificates" / "attachments")
    ATTACH_DIR.mkdir(parents=True, exist_ok=True)

    # 成品 PDF 存放目录（同上，测试要能隔离）
    RESULT_DIR = Path(os.environ.get("CERT_RESULT_DIR") or BASE_DIR / "data" / "certificates" / "results")
    RESULT_DIR.mkdir(parents=True, exist_ok=True)

    # 允许的附件类型：PDF / 图片 / Word
    ALLOWED_ATTACH_EXTENSIONS = {
        ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp",
        ".doc", ".docx",
        # 范本材料经常是一包扫描件 / 一份压缩过的模板，学生懒得一个个拆开传
        ".zip", ".rar", ".7z",
    }
    MAX_ATTACH_SIZE = MAX_ATTACHMENT_BYTES  # 50MB
    MAX_ATTACHMENTS = 5

    # 成品允许的后缀：**只收 PDF 或压缩包**。
    # 成品是要发给对方的正式件，裸图片交不了差；整包扫描件压成一个 zip 是常事，
    # 所以压缩包放行。Word 仍然不收（排版会跑，不像是正式件）
    ALLOWED_RESULT_EXTENSIONS = {".pdf", ".zip", ".rar", ".7z"}
    MAX_RESULT_SIZE = MAX_ATTACHMENT_BYTES
    # 一份证明可能有多份成品：正本、副本、不同单位要的版本各一份
    MAX_RESULTS = 5


    def _safe_attach_name(original: str) -> str:
        """校验附件后缀并生成安全存盘名"""
        ext = Path(original).suffix.lower() if original else ""
        if ext not in ALLOWED_ATTACH_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"不支持的附件类型：{ext or '（无后缀）'}，仅支持 PDF / 图片 / Word / 压缩包",
            )
        return f"{uuid.uuid4().hex}{ext}"


    def _safe_result_name(original: str) -> str:
        """校验成品后缀并生成安全存盘名"""
        ext = Path(original).suffix.lower() if original else ""
        if ext not in ALLOWED_RESULT_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"成品文件只能是 PDF / 压缩包，当前类型：{ext or '（无后缀）'}",
            )
        return f"{uuid.uuid4().hex}{ext}"


    async def _save_attachments(files: list[UploadFile], originals=None, indexes=None) -> list[dict]:
        """校验并落盘一批附件，返回 [{file, name, size}]（提交与修改共用）

        中途校验失败会把这一趟已经落盘的文件删掉再抛 —— 不然磁盘上留一堆没人引用的
        孤儿文件（照原来的写法）。
        """
        if len(files) > MAX_ATTACHMENTS:
            raise HTTPException(status_code=400, detail=f"最多上传 {MAX_ATTACHMENTS} 个附件")

        originals, indexes = originals or [], indexes or []
        if len(originals) != len(indexes) or len(set(indexes)) != len(indexes) or any(i < 0 or i >= len(files) for i in indexes):
            raise HTTPException(400, "原图与附件对应关系无效")
        original_map = dict(zip(indexes, originals))
        saved: list[dict] = []
        try:
            for index, f in enumerate(files):
                if not f.filename:
                    continue
                safe_name = _safe_attach_name(f.filename)
                data = await f.read()
                if len(data) > MAX_ATTACH_SIZE:
                    raise HTTPException(
                        status_code=400,
                        detail=f"附件「{f.filename}」超过 {MAX_ATTACH_SIZE // 1024 // 1024}MB",
                    )
                with open(ATTACH_DIR / safe_name, "wb") as fp:
                    fp.write(data)
                saved.append({"file": safe_name, "name": f.filename, "size": len(data)})
                await save_original(ATTACH_DIR, safe_name, original_map.get(index))
        except BaseException:
            for item in saved:
                remove_with_original(ATTACH_DIR, item["file"])
            raise
        return saved


    def _drop_attachments(items: list[dict]) -> None:
        """删掉一批附件的磁盘文件（撤销、换附件时用；只删文件，不动记录）"""
        for item in items:
            name = item.get("file") if isinstance(item, dict) else None
            if name:
                remove_with_original(ATTACH_DIR, Path(name).name)


    def _load_attachments(req: RequestModel) -> list[dict]:
        """从 TEXT 列解析附件 JSON"""
        if not req.attachments:
            return []
        try:
            items = json.loads(req.attachments)
            if not isinstance(items, list):
                return []
            return [{**item, "raw_name": (original_info(ATTACH_DIR, item.get("file")) or {}).get("name")} for item in items if isinstance(item, dict)]
        except (json.JSONDecodeError, TypeError):
            return []


    def _load_results(req: RequestModel) -> list[dict]:
        """成品列表（TEXT 列里的 JSON）

        老记录只有单份（result_file / result_original_name）。这里在读取时补成一条，
        而不是靠迁移回填：迁移只管结构，数据口径只留这一处，老库打开就能对上。
        """
        try:
            items = json.loads(req.results or "[]")
            items = items if isinstance(items, list) else []
        except (json.JSONDecodeError, TypeError):
            items = []
        if items:
            return [item for item in items if isinstance(item, dict) and item.get("file")]
        if req.result_file:
            return [{
                "file": req.result_file,
                "name": req.result_original_name or req.result_file,
                "size": None,
            }]
        return []


    def _save_results(req: RequestModel, items: list[dict]) -> None:
        """写回成品列表，同时把旧的两个单份字段跟着第一份走

        旧字段还有别处在读（撤销时清理、老前端），不跟着写会出现「列表里有、
        旧字段是空的」这种同一份数据两种说法。
        """
        req.results = json.dumps(items, ensure_ascii=False)
        first = items[0] if items else None
        req.result_file = first["file"] if first else None
        req.result_original_name = first["name"] if first else None


    def _drop_results(items: list[dict]) -> None:
        """删掉一批成品的磁盘文件（删单份、撤销时用）"""
        for item in items:
            name = item.get("file") if isinstance(item, dict) else None
            if name:
                (RESULT_DIR / Path(name).name).unlink(missing_ok=True)


    def _unique_arcname(name: str, used: set[str]) -> str:
        """压缩包内重名时加序号 —— 两个都叫「扫描件.jpg」的话，解压时后一个会盖掉前一个"""
        base = Path(name).name or "附件"
        if base not in used:
            used.add(base)
            return base
        stem, ext = Path(base).stem, Path(base).suffix
        i = 2
        while f"{stem}({i}){ext}" in used:
            i += 1
        arcname = f"{stem}({i}){ext}"
        used.add(arcname)
        return arcname


    def student_files(db: Session, student_id: int) -> list[Path]:
        """该生全部证明申请占用的磁盘文件（附件 + 成品 PDF）

        删学生会连带删掉这些申请记录（见 student_service.delete_student），记录一没，
        文件就成了没人引用的孤儿。所以在删之前先把路径收出来，**等事务提交成功之后**
        再清磁盘 —— 中途失败时文件还得留着（和删学生照片同一个套路）。

        只收集、不动磁盘。
        """
        paths: list[Path] = []
        reqs = (
            db.query(RequestModel)
            .filter(RequestModel.student_id == student_id)
            .all()
        )
        for req in reqs:
            for item in _load_attachments(req):
                name = item.get("file") if isinstance(item, dict) else None
                if name:
                    # 取 basename：存盘名本是 uuid，但手工放进来的文件名不该能跑到目录外
                    paths.append(ATTACH_DIR / Path(name).name)
            for item in _load_results(req):
                name = item.get("file")
                if name:
                    paths.append(RESULT_DIR / Path(name).name)
        return paths


    def _mask_middle(text: str | None) -> str | None:
        """打码成「首＊＊尾」：留首尾各一个字，中间逐字换成＊

        全码成「＊＊＊＊」等于什么都没说，审核的人连这单大概是办什么都不知道；
        留首尾既挡住了细节，又看得出个大概。两字以内的没中间可留，整串打掉。
        """
        if not text:
            return text
        if len(text) <= 2:
            return "＊" * len(text)
        return text[0] + "＊" * (len(text) - 2) + text[-1]


    def _to_response(db: Session, req: RequestModel) -> dict:
        """把 ORM 对象转成响应体（补上学生姓名/学号 + 解析附件）"""
        student = db.query(Student).filter(Student.id == req.student_id).first()
        return {
            "id": req.id,
            "kind": req.kind,
            "student_id": req.student_id,
            "student_name": student.name if student else None,
            "student_no": student.student_no if student else None,
            "title": req.title,
            "recipient": req.recipient,
            "content": req.content,
            "extra_request": req.extra_request,
            "attachments": _load_attachments(req),
            "status": req.status,
            "created_at": req.created_at,
            "reviewer_name": req.reviewer_name,
            "reviewed_at": req.reviewed_at,
            "reject_reason": req.reject_reason,
            "correction_reason": req.correction_reason,
            # 旧字段：第一份成品的名字。前端已改成看 results，留着是为了不打断旧调用
            "result_original_name": req.result_original_name,
            "results": [
                {
                    "index": index,
                    "name": item.get("name") or item.get("file"),
                    "size": item.get("size"),
                }
                for index, item in enumerate(_load_results(req))
            ],
        }


    # ---------- 学生端 ----------

    @router.get("/my", response_model=list[CertificateRequestResponse], summary=f"我的{noun}申请")
    def my_applications(
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ):
        """当前登录学生的所有申请，按时间倒序"""
        student = db.query(Student).filter(Student.student_no == user.student_no).first()
        if not student:
            return []
        rows = (
            db.query(RequestModel)
            .filter(RequestModel.student_id == student.id)
            .order_by(RequestModel.id.desc())
            .all()
        )
        return [_to_response(db, r) for r in rows]


    @router.post("", response_model=CertificateRequestResponse, summary=f"提交{label}申请")
    async def submit_application(
        background: BackgroundTasks,
        title: str = Form(..., min_length=1, max_length=200, description=f"{title_label}"),
        recipient: str = Form("", max_length=200, description=f"{recipient_label}"),
        content: str = Form("", max_length=3000, description=f"{content_label}"),
        extra_request: str = Form("", max_length=1000, description=f"{extra_label}"),
        attachments: list[UploadFile] = File(default=[], description="依据/范本附件，最多 5 个"),
        confirmed: bool = Form(False, description="是否确认信息真实并已联系班委"),
        attachment_originals: list[UploadFile] = File(default=[], description="处理前原图，仅管理员下载"),
        attachment_original_indexes: list[int] = Form(default=[], description="每份原图对应的附件下标，与原图一一配对"),
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
        ip: str = Depends(get_client_ip),
    ):
        """学生提交证明开具申请（multipart form）"""
        if not confirmed:
            raise HTTPException(status_code=400, detail="请勾选确认事项")

        student = db.query(Student).filter(Student.student_no == user.student_no).first()
        if not student:
            raise HTTPException(status_code=400, detail="未找到学生信息")

        saved = await _save_attachments(attachments, attachment_originals, attachment_original_indexes)

        req = RequestModel(
            student_id=student.id,
            title=title.strip(),
            recipient=recipient.strip(),
            content=content.strip(),
            extra_request=extra_request.strip(),
            attachments=json.dumps(saved, ensure_ascii=False),
            status="pending",
        )
        db.add(req)
        db.commit()
        db.refresh(req)

        # 通知管理员。**不排除提交人自己**：管理员给自己提的申请也等着他审
        # （理由见 notify_service.recipients，四个办件提交接口口径一致）
        notify(
            db,
            background,
            recipients(db, roles=APPROVER_ROLES),
            f"有新的{label}申请",
            f"{student.name} 提交了{label}申请（{req.title}），等待你审核",
            level="timeSensitive",
            page=f"/review?tab={kind}",
            topic=f"{kind}:{req.id}",
        )
        return _to_response(db, req)


    @router.get("/{req_id}/attachment/{index}", summary="查看我的申请附件")
    def my_attachment(
        req_id: int,
        index: int = PathParam(..., ge=0, description="附件下标"),
        download: bool = Query(False, description="true=作为附件下载，false=浏览器内预览"),
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
        ip: str = Depends(get_client_ip),
    ):
        """学生查看自己提交的附件

        是 PDF 就盖隐写水印（来源码 crt，file_id 指向 certificate_requests.id）：
        依据/范本是学生自己传的，系统只是转手发出去，泄出去也要能查出「谁取走的」。
        图片按原字节发。预览与下载分开记 action（view / download），靠 download 参数区分。
        """
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        student = db.query(Student).filter(Student.student_no == user.student_no).first()
        if not student or req.student_id != student.id:
            raise HTTPException(status_code=403, detail="无权查看")
        items = _load_attachments(req)
        if index >= len(items):
            raise HTTPException(status_code=404, detail="附件不存在")
        item = items[index]
        file_path = ATTACH_DIR / item["file"]
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="附件文件不存在")
        # 依据/范本是学生自己传上来的，系统只是转手发出去 —— 一样盖水印，
        # 传出去了才知道是谁取走的那一份（是 PDF 才盖，图片照旧原样给）
        log_user_file_access(
            db, user, source=kind, file_id=req.id,
            file_title=f"{req.title or noun}的依据", ip=ip,
            action="download" if download else "view",
        )
        db.commit()
        return watermarked_download_response(
            file_path,
            media_type=guess_media_type(item["name"], item["file"]),
            filename=item["name"],
            token=make_watermark_token(
                req.id, user.student_no, source=TOKEN_SOURCE_CERTIFICATE,
            ),
            disposition="attachment" if download else "inline",
        )


    @router.get(
        "/{req_id}/attachment/{index}/hash",
        response_model=FileHashResponse,
        summary=f"{noun}申请附件哈希（本人，仅非水印文件）",
    )
    def my_attachment_hash(
        req_id: int,
        index: int = PathParam(..., ge=0, description="附件下标"),
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ):
        """权限同 my_attachment；PDF 下载时会盖水印，不提供哈希"""
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        student = db.query(Student).filter(Student.student_no == user.student_no).first()
        if not student or req.student_id != student.id:
            raise HTTPException(status_code=403, detail="无权查看")
        items = _load_attachments(req)
        if index >= len(items):
            raise HTTPException(status_code=404, detail="附件不存在")
        item = items[index]
        file_path = ATTACH_DIR / item["file"]
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="附件文件不存在")
        display_name = item["name"]
        ensure_stable_download(display_name, item["file"])
        return file_hash_payload(file_path, display_name)


    @router.put("/{req_id}", response_model=CertificateRequestResponse, summary=f"修改{noun}申请（未办结时）")
    async def update_application(
        req_id: int,
        title: str = Form(..., min_length=1, max_length=200, description=f"{title_label}"),
        recipient: str = Form("", max_length=200, description=f"{recipient_label}"),
        content: str = Form("", max_length=3000, description=f"{content_label}"),
        extra_request: str = Form("", max_length=1000, description=f"{extra_label}"),
        # 不传附件 = 原来那批不动（前端编辑时没法把服务端的文件再传一遍）；
        # 传了就**整批换掉**，旧文件在提交成功后删。所以「把附件全删光」做不到，
        # 只能换不能减 —— 真要去掉附件，撤销重交
        attachments: list[UploadFile] | None = File(None),
        attachment_originals: list[UploadFile] = File(default=[], description="处理前原图，仅管理员下载"),
        attachment_original_indexes: list[int] = Form(default=[], description="每份原图对应的附件下标，与原图一一配对"),
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
        ip: str = Depends(get_client_ip),
    ):
        """申请人自己改：待受理、待补正这两种状态能改，其余一律 400

        字段是**整套覆盖**，跟重新提交一次一样 —— 少传一个就等于清空它，所以前端
        编辑时必须把原值都带上。

        改完的落点分两种（见 review_flow.resubmit）：原本待补正的回到「已受理」——
        待补正也算已受理，受理没被撤销，只是材料要补齐，补完不必让班委再看一遍；
        原本待受理的仍是待受理，它本来就还没人看过。
        """
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        student = db.query(Student).filter(Student.student_no == user.student_no).first()
        if not student or req.student_id != student.id:
            raise HTTPException(status_code=403, detail="无权修改")
        if req.status not in (STATUS_PENDING, STATUS_CORRECTING):
            raise HTTPException(
                status_code=400,
                detail="该申请已受理，需要修改请联系班委先撤回受理",
            )

        if attachment_originals and not attachments:
            raise HTTPException(400, "原图必须与附件一同提交")
        old_items = _load_attachments(req)
        replaced = bool(attachments)
        if replaced:
            saved = await _save_attachments(attachments, attachment_originals, attachment_original_indexes)
            req.attachments = json.dumps(saved, ensure_ascii=False)

        req.title = title.strip()
        req.recipient = recipient.strip()
        req.content = content.strip()
        req.extra_request = extra_request.strip()
        # 只有「补正后重交」才算办件推进（与 leaves.update 同口径，见那边说明）
        was_correcting = req.status == STATUS_CORRECTING
        resubmit(req)

        log_operation(
            db, user, f"修改{label}申请",
            target=f"{student.student_no} {student.name}",
            detail=f"标题：{req.title}",
            ip=ip,
        )
        db.commit()
        # 提交成功了再删旧附件：反过来的话 commit 一失败，学生手里就只剩一条指着
        # 不存在文件的记录
        if replaced:
            _drop_attachments(old_items)
        db.refresh(req)
        if was_correcting:
            settle_topic(db, f"{kind}:{req.id}")
        return _to_response(db, req)


    @router.delete("/{req_id}", summary=f"撤销{noun}申请（待受理时）")
    def delete_application(
        req_id: int,
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
        ip: str = Depends(get_client_ip),
    ):
        """申请人自己撤：**只有「待受理」能撤**，直接删掉记录和盘上的附件

        已受理的不给撤（那是班委看过、正在走流程的单子，要撤得先让班委撤回受理）；
        待补正的不给撤（是让补材料，不是让放弃，真不想办了跟班委说一声）。
        撤销**不留档、不通知**：撤回一条自己刚交的东西，不需要惊动谁。
        """
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        student = db.query(Student).filter(Student.student_no == user.student_no).first()
        if not student or req.student_id != student.id:
            raise HTTPException(status_code=403, detail="无权撤销")
        if req.status != STATUS_PENDING:
            raise HTTPException(status_code=400, detail="该申请已进入受理流程，不能撤销")

        log_operation(
            db, user, f"撤销{label}申请",
            target=f"{student.student_no} {student.name}",
            detail=f"标题：{req.title}",
            ip=ip,
        )
        items = _load_attachments(req)
        db.delete(req)
        db.commit()
        _drop_attachments(items)
        # 单子撤了，管理员收件箱里那条待办也就作废了（topic 是字符串，记录删了照样对得上）
        settle_topic(db, f"{kind}:{req.id}")
        return {"ok": True}


    def _result_item(req: RequestModel, index: int) -> dict:
        """取第 index 份成品（越界按 404 说清楚，别把 500 甩给用户）"""
        items = _load_results(req)
        if not items:
            raise HTTPException(status_code=404, detail="成品文件尚未上传")
        if index < 0 or index >= len(items):
            raise HTTPException(status_code=404, detail=f"没有第 {index + 1} 份成品")
        item = items[index]
        path = RESULT_DIR / Path(item.get("file") or "").name
        if not path.exists():
            raise HTTPException(status_code=404, detail="成品文件不存在")
        return {**item, "path": path, "name": item.get("name") or path.name}


    def _ensure_result_visible(db: Session, req: RequestModel, user: User) -> None:
        """成品的可见口径：管理员随便下，学生只能下自己的；撤销/未通过都不给"""
        if req.status == STATUS_REVOKED:
            raise HTTPException(status_code=400, detail=f"该申请已撤销，不再提供成品{noun}")
        if req.status != "approved":
            raise HTTPException(status_code=400, detail="申请未通过，暂不能下载")
        if is_admin(user):
            return
        student = db.query(Student).filter(Student.student_no == user.student_no).first()
        if not student or req.student_id != student.id:
            raise HTTPException(status_code=403, detail="无权下载")


    @router.get("/{req_id}/result/{index}", summary=f"下载一份成品{noun}（本人或管理员）")
    def download_result(
        req_id: int,
        index: int,
        download: bool = False,
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
        ip: str = Depends(get_client_ip),
    ):
        """单份成品直接下

        **裸 PDF 一律盖隐写水印**（来源码 crt，file_id 指向 certificate_requests.id），
        令牌记「谁、何时、下载了哪一单」，外流后把文件传回溯源接口就能查出来。
        成品只收 PDF 与压缩包，压缩包按原字节发；单独上传的 PDF 末页左下角加印逐文件校验码，
        7pt 浅灰色，距左、下边约6毫米，不另加页码；打包下载采用相同的码。

        `download=false`（默认）回 inline，给页面上的预览用；带 `download=1` 才是
        下载。两种都记一条下发记录，动作分开写，免得「谁只是看了一眼」被当成下载。
        """
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        _ensure_result_visible(db, req, user)
        item = _result_item(req, index)
        checked = checked_result_pdf(db, req, item, item["path"]) if is_pdf(item["name"]) else None
        # 谁取走了哪一份要留痕：这条记录就是这份 PDF 水印的验真凭据。
        # 预览与下载分开记 —— 前端默认走 inline 预览，点弹窗里的下载才带 download=1
        log_user_file_access(
            db, user, source=kind, file_id=req.id,
            file_title=f"{req.title or noun}的成品：{item['name']}",
            action="download" if download else "view", ip=ip,
        )
        # 证明到手，这件对他就算办完了 —— 「已开好」那条自动算已读（自带 commit）
        settle_topic(db, f"{kind}:{req.id}", student_no=user.student_no)
        # 成品证明谁下走的必须留痕
        return watermarked_download_response(
            item["path"],
            media_type=guess_media_type(item["name"], item["file"]),
            filename=item["name"],
            token=make_watermark_token(
                req.id, user.student_no, source=TOKEN_SOURCE_CERTIFICATE,
            ),
            disposition="attachment" if download else "inline",
            pdf_content=checked,
        )


    @router.get(
        "/{req_id}/result/{index}/hash",
        response_model=FileHashResponse,
        summary=f"成品{noun}哈希（本人或管理员，仅非水印文件）",
    )
    def download_result_hash(
        req_id: int,
        index: int,
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ):
        """权限同 download_result；PDF 下载时会加印校验码并盖水印，不提供哈希"""
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        _ensure_result_visible(db, req, user)
        item = _result_item(req, index)
        display_name = item["name"]
        ensure_stable_download(display_name, item.get("file"))
        return file_hash_payload(item["path"], display_name)


    @router.get("/{req_id}/results/zip", summary=f"打包下载成品{noun}（本人或管理员）")
    def download_results_zip(
        req_id: int,
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
        ip: str = Depends(get_client_ip),
    ):
        """多份成品打成一个 zip

        包里的 PDF **逐份盖水印**（同一个令牌）：不然打个包就把「裸 PDF 必带水印」
        这条口径绕过去了。成品本身是压缩包的，原样放进包里，不再套第二层。
        """
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        _ensure_result_visible(db, req, user)
        items = _load_results(req)
        if not items:
            raise HTTPException(status_code=404, detail="成品文件尚未上传")

        token = make_watermark_token(
            req.id, user.student_no, source=TOKEN_SOURCE_CERTIFICATE,
        )
        buf = io.BytesIO()
        used: set[str] = set()
        packed = 0
        with ZipFile(buf, "w", ZIP_DEFLATED) as bundle:
            for item in items:
                path = RESULT_DIR / Path(item.get("file") or "").name
                if not path.exists():
                    continue
                name = item.get("name") or path.name
                arcname = _unique_arcname(name, used)
                if is_pdf(name):
                    bundle.writestr(arcname, watermark_pdf_bytes(checked_result_pdf(db, req, item, path), token))
                else:
                    bundle.write(path, arcname=arcname)
                packed += 1
        if not packed:
            raise HTTPException(status_code=404, detail="成品文件不存在")

        log_user_file_access(
            db, user, source=kind, file_id=req.id,
            file_title=f"{req.title or noun}的成品（打包 {packed} 份）", ip=ip,
        )
        settle_topic(db, f"{kind}:{req.id}", student_no=user.student_no)
        student = db.query(Student).filter(Student.id == req.student_id).first()
        who = student.name if student else f"id={req.student_id}"
        filename = f"{who}_{noun}成品_{req.id}.zip"
        return Response(
            content=buf.getvalue(),
            media_type="application/zip",
            headers={
                "Content-Disposition": "attachment; filename*=utf-8''" + quote(filename),
                "Cache-Control": "no-store",
            },
        )


    # ---------- 班委及以上 ----------

    @router.get(
        "",
        response_model=list[CertificateRequestResponse],
        summary=f"{noun}申请列表（班委及以上）",
    )
    def list_applications(
        status: str | None = Query(
            None,
            description="按状态筛选：pending/accepted/correcting/approved/rejected/revoked；"
                        "open = 待处理（待受理+已受理），closed = 已办结（已通过+已驳回+已撤销）",
        ),
        keyword: str | None = Query(None, description="按提交人姓名或学号模糊搜索"),
        start: date | None = Query(None, description="提交日期起始，含当天"),
        end: date | None = Query(None, description="提交日期结束，含当天"),
        user: User = Depends(committee_required),
        db: Session = Depends(get_db),
    ):
        query = db.query(RequestModel)
        if status == "open":
            # 「待处理」那一档：受理后状态会从 pending 变成 accepted，只看 pending 的话
            # 「受理」看起来像把申请弄丢了，而菜单红点还照数它（见 review_flow.ADMIN_TODO）
            query = query.filter(RequestModel.status.in_(ADMIN_TODO))
        elif status == "closed":
            # 「已办结」= 三个终态。筛选器上就四档：待处理 / 待补正 / 已办结 / 全部 ——
            # 待受理与已受理合在「待处理」里（都要同一个人动手），已通过、已驳回和已撤销
            # 合在「已办结」里（谁都不用再动手），具体是哪个状态看行上的 tag
            query = query.filter(RequestModel.status.in_(CLOSED))
        elif status:
            query = query.filter(RequestModel.status == status)

        # 同电动车：姓名/学号在学生表，用子查询圈 id
        person_match = keyword_like(keyword, Student.name, Student.student_no)
        if person_match is not None:
            query = query.filter(
                RequestModel.student_id.in_(select(Student.id).where(person_match))
            )
        query = created_between(query, RequestModel.created_at, start, end)

        rows = query.order_by(RequestModel.id.desc()).all()
        items = [_to_response(db, r) for r in rows]
        if not is_admin(user):
            # 班委在这张表上做不了任何操作（受理、审批、看附件、下成品全归管理员），
            # 那申请内容就不该给他看：标题与收文单位只留首尾各一个字，正文、附件、
            # 驳回理由整段遮掉。自己交的单子不遮 —— 那本来就是他自己的申请
            mine = db.query(Student.id).filter(Student.student_no == user.student_no).scalar()
            for item in items:
                if mine is not None and item["student_id"] == mine:
                    continue
                item.update(
                    title=_mask_middle(item["title"]),
                    recipient=_mask_middle(item["recipient"]),
                    content=None,
                    extra_request=None,
                    attachments=[],
                    reject_reason=None,
                    correction_reason=None,
                    result_original_name=None,
                    # 成品名字同样是「这单办的是什么」的线索，班委那边一起遮掉
                    results=[],
                )
        return items


    # ---------- 管理员 ----------

    @router.get("/{req_id}/attachment/{index}/admin", summary="查看申请附件（管理员）")
    def admin_attachment(
        req_id: int,
        index: int = PathParam(..., ge=0, description="附件下标"),
        download: bool = Query(False, description="true=作为附件下载，false=浏览器内预览"),
        original: bool = Query(False, description="下载处理前原图，仅管理员可用"),
        user: User = Depends(admin_required),
        db: Session = Depends(get_db),
        ip: str = Depends(get_client_ip),
    ):
        """管理员查看某条申请的依据/范本

        是 PDF 就盖隐写水印（来源码 crt，file_id 指向 certificate_requests.id），
        令牌记的是下这份文件的管理员。图片按原字节发。预览与下载分开记 action。
        """
        if original and user.role != "admin":
            raise HTTPException(403, "只有管理员可下载原图")
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        items = _load_attachments(req)
        if index >= len(items):
            raise HTTPException(status_code=404, detail="附件不存在")
        item = items[index]
        if original:
            response = original_response(ATTACH_DIR, item["file"])
            log_user_file_access(db, user, source=kind, file_id=req.id, file_title="处理前原图", action="download", ip=ip)
            db.commit()
            return response
        file_path = ATTACH_DIR / item["file"]
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="附件文件不存在")
        # 依据/范本是学生自己传上来的，系统只是转手发出去 —— 一样盖水印，
        # 传出去了才知道是谁取走的那一份（是 PDF 才盖，图片照旧原样给）
        log_user_file_access(
            db, user, source=kind, file_id=req.id,
            file_title=f"{req.title or noun}的依据",
            action="download" if download else "view", ip=ip,
        )
        db.commit()
        return watermarked_download_response(
            file_path,
            media_type=guess_media_type(item["name"], item["file"]),
            filename=item["name"],
            token=make_watermark_token(
                req.id, user.student_no, source=TOKEN_SOURCE_CERTIFICATE,
            ),
            disposition="attachment" if download else "inline",
        )


    @router.get(
        "/{req_id}/attachment/{index}/admin/hash",
        response_model=FileHashResponse,
        summary=f"{noun}申请附件哈希（管理员，仅非水印文件）",
    )
    def admin_attachment_hash(
        req_id: int,
        index: int = PathParam(..., ge=0, description="附件下标"),
        _: User = Depends(admin_required),
        db: Session = Depends(get_db),
    ):
        """权限同 admin_attachment；PDF 下载时会盖水印，不提供哈希"""
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        items = _load_attachments(req)
        if index >= len(items):
            raise HTTPException(status_code=404, detail="附件不存在")
        item = items[index]
        file_path = ATTACH_DIR / item["file"]
        if not file_path.exists():
            raise HTTPException(status_code=404, detail="附件文件不存在")
        display_name = item["name"]
        ensure_stable_download(display_name, item["file"])
        return file_hash_payload(file_path, display_name)


    @router.get("/{req_id}/attachments/zip", summary="打包下载依据/范本（申请人本人或管理员）")
    def download_attachments_zip(
        req_id: int,
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
        ip: str = Depends(get_client_ip),
    ):
        """把这条申请的依据/范本打成一个 zip 带走

        学生一次交五个附件是常事，审核的人一个个点开、再一个个另存太费事；
        多附件时前端直接给这个口子。**申请人本人也能打**：交上去的东西自己留个底、
        或者转给别人对一下都用得上。班委仍然不行 —— 附件内容对他们一律不可见，
        与列表脱敏是同一口径。

        压缩包里保留原始文件名，重名的自动加序号（同名文件存一起，解压时后一个
        会把前一个盖掉）。
        """
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        if not is_admin(user):
            student = db.query(Student).filter(Student.student_no == user.student_no).first()
            if not student or req.student_id != student.id:
                raise HTTPException(status_code=403, detail="无权下载")
        items = _load_attachments(req)
        if not items:
            raise HTTPException(status_code=404, detail="这条申请没有附件")

        buf = io.BytesIO()
        packed = 0
        with ZipFile(buf, "w", ZIP_DEFLATED) as bundle:
            used: set[str] = set()
            for item in items:
                # 存盘名是 uuid，取 basename 防目录穿越；原始名只进压缩包，不碰磁盘路径
                path = ATTACH_DIR / Path(item.get("file") or "").name
                if not path.exists():
                    continue
                arcname = _unique_arcname(item.get("name") or path.name, used)
                bundle.write(path, arcname=arcname)
                packed += 1
        if not packed:
            raise HTTPException(status_code=404, detail="附件文件不存在")

        student = db.query(Student).filter(Student.id == req.student_id).first()
        who = student.name if student else f"id={req.student_id}"
        log_user_file_access(
            db, user, source=kind, file_id=req.id,
            file_title=f"{req.title or noun}的依据（打包）", ip=ip,
        )
        db.commit()
        filename = f"{who}_{noun}依据_{req.id}.zip"
        return Response(
            content=buf.getvalue(),
            media_type="application/zip",
            headers={
                "Content-Disposition": "attachment; filename*=utf-8''" + quote(filename),
                "Cache-Control": "no-store",
            },
        )


    @router.post(
        "/{req_id}/attachments",
        response_model=CertificateRequestResponse,
        summary="补录依据/范本附件（管理员）",
    )
    async def append_attachments(
        req_id: int,
        files: list[UploadFile] = File(..., description="依据/范本附件，累计不超过 5 个"),
        user: User = Depends(admin_required),
        db: Session = Depends(get_db),
        ip: str = Depends(get_client_ip),
    ):
        """学生提交时依据/范本是选填的，没交或交得不够，由管理员补上。

        只**追加**不替换：替换会把学生原来那批冲掉，补一个丢两个。累计最多 5 个，
        与提交时同一个上限。补材料不改变审核状态，也不发通知 —— 请假补证明也是这个口径。
        已撤销的单子不给补，那条记录只剩下归档的意义。
        """
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        if req.status == STATUS_REVOKED:
            raise HTTPException(status_code=400, detail="该申请已撤销，不能再补材料")

        items = _load_attachments(req)
        room = MAX_ATTACHMENTS - len(items)
        if room <= 0:
            raise HTTPException(status_code=400, detail=f"依据/范本已达 {MAX_ATTACHMENTS} 个上限")

        # 浏览器没选文件时可能送来一个 filename 为空的空文件，滤掉再判空
        picked = [f for f in files if f.filename]
        if not picked:
            raise HTTPException(status_code=400, detail="请选择要补的文件")
        if len(picked) > room:
            raise HTTPException(status_code=400, detail=f"最多还能补 {room} 个")

        saved = await _save_attachments(picked)
        req.attachments = json.dumps(items + saved, ensure_ascii=False)

        student = db.query(Student).filter(Student.id == req.student_id).first()
        log_operation(
            db, user, f"补录{noun}依据",
            target=student.name if student else f"id={req.student_id}",
            detail=f"标题：{req.title}，补了 {len(saved)} 个",
            ip=ip,
        )
        try:
            db.commit()
        except Exception:
            # 库里没存上，磁盘上这几个也别留着 —— 没人引用得到
            db.rollback()
            for item in saved:
                (ATTACH_DIR / item["file"]).unlink(missing_ok=True)
            raise
        db.refresh(req)
        return _to_response(db, req)


    @router.post("/{req_id}/accept", summary="受理申请（管理员）")
    def accept_application(
        req_id: int,
        user: User = Depends(admin_required),
        db: Session = Depends(get_db),
        ip: str = Depends(get_client_ip),
    ):
        """受理：这份材料看过了，可以进入审批

        前端在管理员打开附件时顺手发一个，另有一个「受理」按钮兜底 —— 证明的附件是
        **可选**的，一条没带附件的申请没有「打开材料」这个动作，只靠自动受理会永久卡死。
        已经受理过的原样返回（幂等）。

        **不发通知**（用户口径）：受理只是审批人自己的一步，学生那边只看到状态变了；
        也不碰 reviewer_no / reviewed_at —— 那是审批结果的一部分。
        """
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        if accept(req):
            student = db.query(Student).filter(Student.id == req.student_id).first()
            log_operation(
                db, user, f"受理{label}申请",
                target=student.name if student else f"id={req.student_id}",
                detail=f"标题：{req.title}",
                ip=ip,
            )
            db.commit()
            db.refresh(req)
        return _to_response(db, req)


    @router.post("/{req_id}/unaccept", summary="撤回受理（管理员）")
    def unaccept_application(
        req_id: int,
        user: User = Depends(admin_required),
        db: Session = Depends(get_db),
        ip: str = Depends(get_client_ip),
    ):
        """受理点错了的回头路：已受理 → 待受理

        只退受理，不动审批结果 —— 已办结（通过/驳回）的单子本来就退不回来：审批一旦
        发出（通知已推送、成品 PDF 已上传），静默改写等于篡改已发出的正式单据
        （与「补签字不重审」同一条口径）。
        """
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        if not unaccept(req):
            raise HTTPException(status_code=400, detail="该申请不在「已受理」状态，撤回不了")
        student = db.query(Student).filter(Student.id == req.student_id).first()
        log_operation(
            db, user, f"撤回受理{label}申请",
            target=student.name if student else f"id={req.student_id}",
            detail=f"标题：{req.title}",
            ip=ip,
        )
        db.commit()
        db.refresh(req)
        return _to_response(db, req)


    @router.post("/{req_id}/correcting", summary="退回补正（管理员）")
    def correcting_application(
        req_id: int,
        body: CertificateCorrectRequest,
        background: BackgroundTasks,
        user: User = Depends(admin_required),
        db: Session = Depends(get_db),
        ip: str = Depends(get_client_ip),
    ):
        """材料不对，打回让申请人补齐（带理由，申请人看得见）

        和驳回分开：驳回是「这件事不批了」，补正是「补齐了还能批」。学生改完重交会回到
        「已受理」—— 受理没被撤销，不必让班委再看一遍。

        退回补正**要发通知**：这是一句需要学生动手的交代，不喊一声他不会知道材料被退回来了。
        """
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        if not correct(req, body.reason):
            raise HTTPException(status_code=400, detail="只有已受理的申请才能退回补正")
        student = db.query(Student).filter(Student.id == req.student_id).first()
        log_operation(
            db, user, f"退回补正{label}申请",
            target=student.name if student else f"id={req.student_id}",
            detail=f"理由：{body.reason.strip()}",
            ip=ip,
        )
        targets = recipients(db, only_no=student.student_no) if student else None
        db.commit()
        db.refresh(req)

        if targets:
            # 退补正这一下就把待办了结了，先清再发（新消息得保持未读）
            settle_topic(db, f"{kind}:{req.id}")
            notify(
                db, background, targets, f"{label}申请需要补交材料",
                f"标题：{req.title}，理由：{clip(req.correction_reason)}",
                level="timeSensitive", page=f"/{kind}?tab=record",
                topic=f"{kind}:{req.id}",
            )
        return _to_response(db, req)


    @router.post("/{req_id}/approve", summary="通过申请（管理员）")
    def approve_application(
        req_id: int,
        background: BackgroundTasks,
        user: User = Depends(admin_required),
        db: Session = Depends(get_db),
        ip: str = Depends(get_client_ip),
    ):
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        # 已经通过的重复点一次算无事发生（幂等）；其余的交给守卫 —— 得先受理过，
        # 已驳回的也不能再翻成通过（这条原先漏着）
        if req.status == "approved":
            return {"message": "已通过"}
        require_accepted(req)
        req.status = "approved"
        req.reviewer_no = user.student_no
        req.reviewer_name = account_name(db, user)
        req.reviewed_at = datetime.now()
        req.reject_reason = None

        student = db.query(Student).filter(Student.id == req.student_id).first()
        log_operation(
            db, user, f"通过{label}",
            target=student.name if student else f"id={req.student_id}",
            detail=f"标题：{req.title}，{recipient_label}：{req.recipient}",
            ip=ip,
        )
        targets = recipients(db, only_no=student.student_no) if student else None
        db.commit()

        if targets:
            settle_topic(db, f"{kind}:{req.id}")
            notify(
                db, background, targets, f"{label}申请已通过",
                f"你的{noun}申请（{req.title}）已通过，请在成品上传后下载",
                level="timeSensitive", page=f"/{kind}?tab=record",
                topic=f"{kind}:{req.id}",
            )
        return {"message": "已通过"}


    @router.post("/{req_id}/reject", summary="驳回申请（管理员）")
    def reject_application(
        req_id: int,
        body: CertificateRejectRequest,
        background: BackgroundTasks,
        user: User = Depends(admin_required),
        db: Session = Depends(get_db),
        ip: str = Depends(get_client_ip),
    ):
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        # 原先这里一句检查都没有：已通过的单子还能再驳回一次，状态当场翻回去
        require_accepted(req)
        req.status = "rejected"
        req.reviewer_no = user.student_no
        req.reviewer_name = account_name(db, user)
        req.reviewed_at = datetime.now()
        req.reject_reason = body.reason.strip()

        student = db.query(Student).filter(Student.id == req.student_id).first()
        log_operation(
            db, user, f"驳回{label}",
            target=student.name if student else f"id={req.student_id}",
            detail=f"原因：{body.reason}",
            ip=ip,
        )
        targets = recipients(db, only_no=student.student_no) if student else None
        db.commit()

        if targets:
            settle_topic(db, f"{kind}:{req.id}")
            notify(
                db, background, targets, f"{label}申请被驳回",
                f"标题：{req.title}，理由：{clip(req.reject_reason)}",
                level="timeSensitive", page=f"/{kind}?tab=record",
                topic=f"{kind}:{req.id}",
            )
        return {"message": "已驳回"}


    @router.post("/{req_id}/revoke", summary="撤销已通过的申请（管理员）")
    def revoke_application(
        req_id: int,
        background: BackgroundTasks,
        user: User = Depends(admin_required),
        db: Session = Depends(get_db),
        ip: str = Depends(get_client_ip),
    ):
        """把一条已通过的申请撤了：状态变成「已撤销」，申请人不能再编辑、不再下载成品

        **撤销是终态，没有反向操作**：撤销后它也不能再批，成品也不能再上传（上传接口
        要求已通过）。要发通知 —— 申请人可能已经拿到打印件，不喊一声不会知道作废了。
        """
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        if req.status != "approved":
            raise HTTPException(status_code=400, detail="只有已通过的申请才能撤销")

        req.status = STATUS_REVOKED
        student = db.query(Student).filter(Student.id == req.student_id).first()
        log_operation(
            db, user, f"撤销已通过的{label}",
            target=student.name if student else f"id={req.student_id}",
            detail=f"标题：{req.title}",
            ip=ip,
        )
        targets = recipients(db, only_no=student.student_no) if student else None
        db.commit()

        if targets:
            settle_topic(db, f"{kind}:{req.id}")
            notify(
                db, background, targets, f"{label}申请已撤销",
                f"你的{noun}申请（{req.title}）已被管理员撤销",
                level="timeSensitive", page=f"/{kind}?tab=record",
                topic=f"{kind}:{req.id}",
            )
        return {"message": "已撤销"}


    @router.post("/{req_id}/results", summary=f"上传成品{noun}（管理员，最多 5 份）")
    async def upload_results(
        req_id: int,
        background: BackgroundTasks,
        files: list[UploadFile] = File(..., description="成品 PDF / 压缩包"),
        user: User = Depends(admin_required),
        db: Session = Depends(get_db),
        ip: str = Depends(get_client_ip),
    ):
        """管理员上传成品证明，**追加**到已有的成品里，最多 5 份

        一份证明可能是正本 + 副本，也可能是整包扫描件压成一个 zip，所以按列表存。
        只有从「一份都没有」变成「有」的时候才通知申请人 —— 一次补传三份不该发三条。
        """
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        if req.status != "approved":
            raise HTTPException(status_code=400, detail="申请未通过，不能上传成品")

        incoming = [f for f in files if f.filename]
        if not incoming:
            raise HTTPException(status_code=400, detail="请选择成品文件")
        items = _load_results(req)
        if len(items) + len(incoming) > MAX_RESULTS:
            raise HTTPException(
                status_code=400,
                detail=f"成品最多 {MAX_RESULTS} 份，已有 {len(items)} 份，还能传 {max(MAX_RESULTS - len(items), 0)} 份",
            )

        saved: list[dict] = []
        try:
            for f in incoming:
                safe_name = _safe_result_name(f.filename)
                data = await f.read()
                if len(data) > MAX_RESULT_SIZE:
                    raise HTTPException(
                        status_code=400,
                        detail=f"成品「{f.filename}」超过 {MAX_RESULT_SIZE // 1024 // 1024}MB",
                    )
                with open(RESULT_DIR / safe_name, "wb") as fp:
                    fp.write(data)
                saved.append({"file": safe_name, "name": f.filename, "size": len(data)})
        except HTTPException:
            # 中途失败先把这一趟落盘的文件删掉，别留孤儿
            _drop_results(saved)
            raise

        had_result = bool(items)
        _save_results(req, items + saved)

        student = db.query(Student).filter(Student.id == req.student_id).first()
        log_operation(
            db, user, f"上传{noun}成品",
            target=student.name if student else f"id={req.student_id}",
            detail=f"标题：{req.title}，文件名：{'、'.join(f.filename for f in incoming)}",
            ip=ip,
        )
        targets = recipients(db, only_no=student.student_no) if student else None
        db.commit()

        if targets and not had_result:
            # 成品一上传，之前那句「请在成品上传后下载」就过时了，先清再发
            settle_topic(db, f"{kind}:{req.id}")
            notify(
                db, background, targets, f"{noun}{ready_verb}",
                f"你的{noun}（{req.title}）{ready_verb}，现在可以下载",
                level="timeSensitive", page=f"/{kind}?tab=record",
                topic=f"{kind}:{req.id}",
            )
        return {
            "message": "上传成功",
            "results": [
                {"index": i, "name": item.get("name"), "size": item.get("size")}
                for i, item in enumerate(_load_results(req))
            ],
        }


    @router.delete("/{req_id}/result/{index}", summary=f"删除一份成品{noun}（管理员）")
    def delete_result(
        req_id: int,
        index: int,
        user: User = Depends(admin_required),
        db: Session = Depends(get_db),
        ip: str = Depends(get_client_ip),
    ):
        """传错了、传重了要能撤掉一份

        删完一份不剩的话，申请人那边的按钮会自动退回「成品上传中」。
        """
        req = db.query(RequestModel).filter(RequestModel.id == req_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="申请不存在")
        items = _load_results(req)
        if index < 0 or index >= len(items):
            raise HTTPException(status_code=404, detail=f"没有第 {index + 1} 份成品")

        removed = items[index]
        _save_results(req, items[:index] + items[index + 1:])

        student = db.query(Student).filter(Student.id == req.student_id).first()
        log_operation(
            db, user, f"删除{noun}成品",
            target=student.name if student else f"id={req.student_id}",
            detail=f"标题：{req.title}，文件名：{removed.get('name') or removed.get('file')}",
            ip=ip,
        )
        db.commit()
        _drop_results([removed])
        return {
            "message": "已删除",
            "results": [
                {"index": i, "name": item.get("name"), "size": item.get("size")}
                for i, item in enumerate(_load_results(req))
            ],
        }

    if kind == "submission":
        for route in router.routes:
            route.description = route.description.replace("证明开具", label).replace("证明标题", title_label).replace("收文单位", recipient_label).replace("证明正文", content_label).replace("其他要求", extra_label).replace("证明", noun)

    return SimpleNamespace(router=router, ATTACH_DIR=ATTACH_DIR, RESULT_DIR=RESULT_DIR,
                           student_files=student_files, load_results=_load_results)
