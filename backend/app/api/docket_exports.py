"""管理员按办件类型导出表格及申请附件。"""

from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User, Student
from ..services import log_operation
from ..services import docket_export_service as exports
from .deps import admin_required, get_client_ip

router = APIRouter(prefix="/api/docket-exports", tags=["办件记录导出"])


class ExportFileResponse(FileResponse):
    """下载完成或连接中断均清理临时文件。"""

    def __init__(self, path, *, directory, **kwargs):
        super().__init__(path, **kwargs)
        self.directory = directory

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.directory.cleanup()


@router.get(
    "/{kind}",
    summary="管理员导出办件记录 Excel，可打包申请材料与已上传成品",
    response_class=FileResponse,
    responses={
        200: {
            "description": "Excel 文件；勾选附件且有可用文件时为 ZIP。Content-Length 提供真实下载大小。",
            "content": {
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
                    "schema": {"type": "string", "format": "binary"}
                },
                "application/zip": {"schema": {"type": "string", "format": "binary"}},
            },
        }
    },
)
def export_dockets(
    kind: Literal[
        "change",
        "leave",
        "evpass",
        "certificate",
        "submission",
        "signphoto",
        "archive",
        "export",
        "feedback",
    ],
    request: Request,
    scope: Literal["all", "current", "range"] = Query(
        "current",
        description="all 全部；current 当前列表筛选的所有分页；range 指定提交时间",
    ),
    attachments: bool = Query(
        False, description="是否连同申请材料和已上传成品打包；没有可用附件时返回 Excel"
    ),
    status: str | None = Query(None, description="current 范围使用的页面状态筛选"),
    keyword: str | None = Query(None, description="current 范围使用的页面关键词"),
    start: date | None = Query(
        None, description="current 范围使用的提交起始日（含当天）"
    ),
    end: date | None = Query(
        None, description="current 范围使用的提交结束日（含当天）"
    ),
    since: datetime | None = Query(
        None, description="range 范围的提交起始时间，含边界，站点本地时间"
    ),
    until: datetime | None = Query(
        None, description="range 范围的提交结束时间，含边界，站点本地时间"
    ),
    user: User = Depends(admin_required),
    db: Session = Depends(get_db),
):
    if scope != "current":
        status = keyword = start = end = None
    if scope == "current" and start and end and start > end:
        raise HTTPException(400, "提交日期的开始不能晚于结束")
    if scope == "range":
        if not since or not until or since.tzinfo or until.tzinfo or since > until:
            raise HTTPException(
                400, "请选择有效的提交起止时间，开始不能晚于结束（使用本地时间）"
            )
        # 先按日缩小查询，再精确到秒；请假仍沿用批次筛选规则。
        start, end = since.date(), until.date()
    rows = exports.select_rows(db, kind, status, keyword, start, end)
    if scope == "range":
        rows = [row for row in rows if since <= row.created_at <= until]
    if not rows:
        raise HTTPException(400, "所选范围没有可导出的办件记录")
    directory, path, count, missing = exports.generate(
        db, kind, rows, attachments, operator_no=user.student_no
    )
    try:
        label = exports.KINDS[kind][0]
        log_operation(
            db,
            user,
            "导出办件记录",
            target=label,
            detail=f"范围={scope}，状态={status or '全部'}，关键词={keyword or '无'}，时间={since if scope == 'range' else start} 至 {until if scope == 'range' else end}，{len(rows)}条，附件打包={'是' if attachments else '否'}，附件{count}份，缺失{missing}份",
            ip=get_client_ip(request),
            target_student_nos=[
                no
                for (no,) in db.query(Student.student_no)
                .filter(Student.id.in_({row.student_id for row in rows}))
                .all()
            ],
        )
        db.commit()
        return ExportFileResponse(
            path,
            directory=directory,
            media_type="application/zip"
            if path.suffix == ".zip"
            else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=f"{label}_{datetime.now():%Y%m%d_%H%M%S}{path.suffix}",
            headers={"Cache-Control": "no-store"},
        )
    except BaseException:
        directory.cleanup()
        raise
