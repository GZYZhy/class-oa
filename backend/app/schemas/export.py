"""导出申请相关 Schema"""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


class ExportRequestCreate(BaseModel):
    """创建导出申请"""
    export_type: str = Field(
        ..., description="导出类型：excel_list / pdf_individual / photo_zip"
    )
    scope_type: str = Field(..., description="范围类型：all / filtered / selected / id_range")
    scope_param: Optional[dict] = Field(default=None, description="范围参数（JSON）")
    fields: Optional[List[str]] = Field(default=None, description="导出字段列表（Excel 用）")
    photo_types: Optional[List[str]] = Field(
        default=None, description="照片类型列表（photo_zip 用）"
    )
    # 个人信息表要带哪几栏：attendance / dockets / grades / remark。
    # 不给就是只带备注（默认口径见 api/exports.py 的 DEFAULT_PDF_SECTIONS）
    pdf_sections: Optional[List[str]] = Field(
        default=None, description="PDF 包含栏：attendance/dockets/grades/remark"
    )
    # 申请事由：审核的第一依据，**必填**。
    # 这里只卡长度；「去掉首尾空白后不能为空」要在接口里判 ——
    # 光填几个空格也能过长度的校验，那种事由等于没写
    reason: str = Field(
        ..., min_length=1, max_length=500, description="申请事由（必填，给审核人看）"
    )


class ExportRequestResponse(BaseModel):
    """导出申请详情"""
    id: int
    student_id: Optional[int] = None
    student_no: str
    student_name: str
    export_type: str
    scope_type: str
    scope_param: Optional[dict] = None
    fields: Optional[List[str]] = None
    photo_types: Optional[List[str]] = None
    # 申请时勾了哪几栏（PDF 才有）。审批人照它核对申请人拿了什么
    pdf_sections: Optional[List[str]] = None
    pdf_section_labels: Optional[List[str]] = None
    # 申请事由。老申请没这一栏，返回 None 而不是空串，前端据此决定要不要占一行
    reason: Optional[str] = None
    file_original_name: Optional[str] = None
    status: str
    reviewer_name: Optional[str] = None
    reviewer_no: Optional[str] = None
    reject_reason: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    # 批准后 24 小时内可下载；expires_at 由后端算好，前端只负责展示
    expires_at: Optional[datetime] = None
    is_expired: bool = False
    error_msg: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class ExportRequestListResponse(BaseModel):
    """导出申请列表（分页）"""
    total: int
    items: List[ExportRequestResponse]


class ExportTargetStudent(BaseModel):
    student_no: str
    name: str


class ExportDetailField(BaseModel):
    prop: str
    label: str


class ExportRequestDetailResponse(BaseModel):
    """审批页的导出详情：被导出人名单与字段"""

    request: ExportRequestResponse
    students: List[ExportTargetStudent]
    fields: List[ExportDetailField]
    field_summary: str
    # 个人信息表勾了哪几栏（attendance/dockets/grades/remark → 中文名）。
    # 只有 PDF 导出非空 —— 审批人要靠它看清「这份表里有没有考勤和成绩」
    pdf_sections: List[ExportDetailField] = []
    sensitive_fields: List[ExportDetailField] = []
    sensitive_notice: str = ""
    total: int


class ExportRejectRequest(BaseModel):
    """驳回申请"""
    reason: str = Field(..., min_length=1, max_length=500, description="驳回理由")
