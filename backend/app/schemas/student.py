import json
from datetime import date, datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


class RemarkAttachment(BaseModel):
    """备注附件项（格式与 NoticeAttachment 一致）"""
    index: int = 0   # 前端用的下标（下载时定位用），不是库字段
    file: str = ""   # 存盘名（UUID + 后缀）
    name: str = ""   # 原始文件名
    size: int = 0    # 字节数


class StudentBase(BaseModel):
    """学生信息基础 schema"""
    student_no: Optional[str] = Field(None, description="学号")
    name: Optional[str] = Field(None, description="姓名")
    gender: Optional[str] = Field(None, description="性别")
    major: Optional[str] = Field(None, description="专业")
    class_name: Optional[str] = Field(None, description="班级")
    birth_date: Optional[date] = Field(None, description="出生日期")
    ethnicity: Optional[str] = Field(None, description="民族")
    political_status: Optional[str] = Field(None, description="政治面貌")
    hometown: Optional[str] = Field(None, description="生源地")
    id_card: Optional[str] = Field(None, description="身份证号")
    exam_no: Optional[str] = Field(None, description="考生号")
    exam_category: Optional[str] = Field(None, description="考生类别")
    subject_type: Optional[str] = Field(None, description="科类")
    exam_type: Optional[str] = Field(None, description="考试类型")
    admission_batch: Optional[str] = Field(None, description="录取批次")
    gaokao_score: Optional[int] = Field(None, description="高考总分")
    high_school: Optional[str] = Field(None, description="毕业中学")
    registration_status: Optional[str] = Field(None, description="报到状态")
    registration_time: Optional[datetime] = Field(None, description="报到时间")
    school_status: Optional[str] = Field("正常", description="在校状态")
    phone: Optional[str] = Field(None, description="本人电话")
    family_phone: Optional[str] = Field(None, description="家庭电话")
    qq: Optional[str] = Field(None, description="QQ号码")
    email: Optional[str] = Field(None, description="本人电子邮箱")
    family_address: Optional[str] = Field(None, description="家庭通信地址")
    postal_code: Optional[str] = Field(None, description="邮政编码")
    dormitory: Optional[str] = Field(None, description="宿舍")
    bed: Optional[str] = Field(None, description="床位")
    class_position: Optional[str] = Field(None, description="班委职务")
    league_position: Optional[str] = Field(None, description="团学会职务")
    is_poor: Optional[str] = Field("否", description="是否贫困生")
    # 是否走读。班委可见：晚间联系、临时集合都要先知道谁不在校
    is_commuting: Optional[str] = Field("否", description="是否走读")
    remark: Optional[str] = Field(None, description="备注")
    gaokao_photo: Optional[str] = Field(None, description="高考照片URL")
    on_site_photo: Optional[str] = Field(None, description="实地采集照片URL")
    id_photo: Optional[str] = Field(None, description="自备证件照URL")


class StudentCreate(StudentBase):
    """创建学生 schema"""
    student_no: str = Field(..., description="学号")
    name: str = Field(..., description="姓名")


class StudentUpdate(StudentBase):
    """更新学生 schema"""
    pass


class StudentResponse(StudentBase):
    """学生信息响应 schema"""
    id: int
    remark_attachments: list[RemarkAttachment] = []
    # 敏感字段是否被隐藏了。前端据此决定要不要显示「申请完整档案」入口，
    # 不要靠某个字段是不是 null 来判断 —— 档案本来就可能没填
    sensitive_hidden: bool = False

    @field_validator("remark_attachments", mode="before")
    @classmethod
    def parse_remark_attachments(cls, v):
        """库里存的是 JSON 字符串，转成列表并补上 index（下载时按下标定位）"""
        if isinstance(v, list):
            return v
        if isinstance(v, str) and v.strip():
            try:
                items = json.loads(v)
                for i, item in enumerate(items):
                    item["index"] = i
                return items
            except (json.JSONDecodeError, TypeError):
                return []
        return []

    class Config:
        from_attributes = True


class StudentListItem(StudentResponse):
    """列表项：比通用字段多一个「有没有签字图」

    只暴露存在与否，不给文件名 —— 签字图本身仍然只能走审批查看。
    批量签字工具靠它筛出还没签字的人，省得逐个查状态接口。
    """
    has_sign_photo: bool = False


class StudentListResponse(BaseModel):
    """学生列表响应"""
    total: int
    items: list[StudentListItem]


class StudentCreateResponse(BaseModel):
    """新增学生的返回：学生本体 + 随学生一起开出来的登录账号

    形状对齐 admin.py 的 ResetPasswordResponse，语义也一致：
    只有密码退化成「学号后 6 位」时才把明文回带 —— 那等于公开信息、
    本来就不是秘密，回带是为了让管理员知道要单独提醒谁去改密。
    有身份证号时密码是身份证后 6 位，属于隐私，不在这里回显。
    """
    message: str
    student: StudentResponse
    password: Optional[str] = Field(None, description="仅退化为学号后 6 位时返回")
    fallback: bool = Field(False, description="密码是否因缺身份证号而退化")


class DrawLogRequest(BaseModel):
    """抽签结果上报

    和点名一样只写一条操作日志。**故意只收人数，不收抽中名单** ——
    抽签结果是当场用掉的，把名字留下来反而成了「谁被抽中过」的名册。
    """
    scope: str = Field(..., description="抽取范围：从表格里选 / 男生 / 女生 / 全班")
    count: int = Field(..., ge=0, description="本次抽中的人数")


class BatchDeleteRequest(BaseModel):
    """批量删除学生的请求体"""
    ids: list[int] = Field(..., description="要删除的学生 id 列表")


# 班委查看**别人**时能看到的字段。不在这个集合里的一律置空 ——
# 用「白名单」而不是「黑名单」，以后再加敏感字段时默认就是隐藏的，不会漏。
# 管理员、本人、以及拿到完整档案授权的人不受这份清单限制。
COMMITTEE_VISIBLE_FIELDS = frozenset({
    "id",
    "student_no", "name", "gender", "major", "class_name",
    "ethnicity", "political_status", "hometown",
    "school_status", "phone", "dormitory",
    "class_position", "league_position",
    # 走读：住宿方式不是隐私，班委安排晚间联系、临时集合都要用到它
    "is_commuting",
    "remark", "remark_attachments",
    # 三张照片里给班委看高考照和自备证件照；实地采集照片也在排除之列
    "gaokao_photo", "id_photo",
})


def student_response(
    student: Any,
    viewer_role: str = "student",
    *,
    is_self: bool = False,
    archive_access: bool = False,
) -> StudentResponse:
    """按查看者角色裁剪字段后再输出

    - 管理员：完整档案
    - 本人：完整档案（普通学生的备注仍然隐藏，备注是班委内部记录）
    - 班委看别人：只保留 COMMITTEE_VISIBLE_FIELDS，其余字段置空；
      拿到管理员批准的完整档案授权（archive_access=True）时恢复完整档案
    - 普通学生：只能看自己（调用方已拦截看别人），备注隐藏

    `sensitive_hidden` 告诉前端这次是不是裁剪过的，详情页据此提示「申请完整档案」。
    """
    data = StudentResponse.model_validate(student)
    if viewer_role == "student":
        data.remark = None
        data.remark_attachments = []
    elif viewer_role == "committee" and not is_self and not archive_access:
        for field in StudentResponse.model_fields:
            # 这个标记本身不是档案字段，不在白名单里，别被一起清成 None
            if field == "sensitive_hidden":
                continue
            if field not in COMMITTEE_VISIBLE_FIELDS:
                setattr(data, field, None)
        data.sensitive_hidden = True
    return data


def student_list_item(
    student: Any,
    viewer_role: str,
    *,
    is_self: bool = False,
) -> "StudentListItem":
    """列表项：先按角色裁剪字段，再补上「有没有签字图」

    列表不套用完整档案授权 —— 授权是按单个学生、限时开放的，用于详情页；
    不能让一次批准把整个名单页的敏感列都放开。
    """
    data = student_response(student, viewer_role, is_self=is_self)
    return StudentListItem(
        **data.model_dump(),
        has_sign_photo=bool(getattr(student, "sign_photo", None)),
    )
