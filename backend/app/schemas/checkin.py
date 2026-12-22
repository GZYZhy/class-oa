"""签到相关 schema

状态（ongoing/ended）和「能不能签」由 services/checkin_service.py 算好塞进来，
前端只认字段，不自己拿时间重算。
"""

from datetime import datetime
from typing import Literal

from .schedule import ScheduleOccurrenceRef

from pydantic import BaseModel, Field


class CheckinLocationIn(BaseModel):
    """发布时选的地点。坐标必须是 GCJ-02（高德坐标系）"""
    lat: float = Field(..., ge=-90, le=90, description="纬度")
    lng: float = Field(..., ge=-180, le=180, description="经度")
    radius_m: int = Field(500, ge=100, le=10000, description="允许的偏移范围（米）")
    name: str = Field("", max_length=200, description="地点名称，可手填")


class CheckinCreate(BaseModel):
    schedule: ScheduleOccurrenceRef | None = Field(None, description="可选关联一条具体日程")
    mode: Literal["fixed", "rolling"] = Field("fixed", description="签到方式：fixed 固定链接；rolling 现场滚动二维码")
    qr_interval: Literal[20, 30, 45] = Field(30, description="滚动码刷新间隔（秒），可选20、30、45，默认30")
    title: str = Field(..., min_length=1, max_length=100, description="标题")
    remark: str = Field("", max_length=500, description="备注，空串 = 没写")
    targets: list[str] = Field(
        ..., min_length=1, max_length=500, description="范围内学生的学号"
    )
    # 为空 = 发布即可签（兼容老前端）。新前端总会带上，默认是「现在」
    start_at: datetime | None = Field(None, description="开始时间，为空 = 发布即可签")
    end_at: datetime = Field(..., description="截止时间")
    grace_minutes: int = Field(0, ge=0, le=1440, description="独立宽限期（分钟），截止后仍记到；0关闭")
    late_minutes: int = Field(0, ge=0, le=1440, description="独立迟到期（分钟），接在宽限期之后；0关闭")
    require_photo: bool = Field(False, description="是否要求上传一张照片")
    # 默认要求现场拍：签到的意义就是「人确实在这」，从相册里翻一张旧图能绕过去
    camera_only: bool = Field(True, description="照片是否只能现场拍摄（关闭则可从相册/文件选）")
    # 默认提醒，与投票 / 收集同一口径；发布即可签时立即发，未来开始时到点发
    notify_on_start: bool = Field(True, description="到开始时间是否提醒范围内的人")
    location: CheckinLocationIn | None = None


class CheckinLocationResponse(BaseModel):
    lat: float
    lng: float
    radius_m: int
    name: str = ""


class CheckinTitleUpdate(BaseModel):
    """改签到的标题

    列表的「备注」列显示的就是标题，关键词搜索也搜它 ——
    所以这个接口改的是标题，不是发布时那句补充说明。
    标题不能清空：空标题在列表里认不出是哪次签到，也没法搜。
    """
    title: str = Field(..., max_length=100, description="签到标题，不能为空")


class CheckinTargetResponse(BaseModel):
    """班委看签到详情时，每个目标的状态

    `on_leave` 是「截止时刻持有已批准请假」—— 他们仍然可以签到，签了就更算「到」；
    没签才按请假结算。前端据此在「待签到」旁边标一句「请假中」。

    `status` 是结算后那条考勤明细里的出勤状态（present/late/leave/absent），未结算为空。
    结算后班委在详情里改状态，读写的都是考勤明细，两边不会各说各话。
    """
    student_no: str
    student_name: str
    signed_at: datetime | None = None
    arrival_at: datetime | None = Field(None, description="本次提交采用的有效进入或上传资格时间")
    distance_m: int | None = None
    on_leave: bool = False
    status: str = ""
    photo_url: str = ""


class CheckinListItem(BaseModel):
    id: int
    code: str
    mode: str = "fixed"
    qr_interval: int = 30
    title: str
    status: str
    created_by_name: str = ""
    created_at: datetime | None = None
    # 为空 = 老数据（发布即可签）
    start_at: datetime | None = None
    end_at: datetime
    grace_minutes: int = 0
    late_minutes: int = 0
    present_until: datetime | None = Field(None, description="记到的截止边界（含配置宽限）；提前结束时为提前结束时刻")
    close_at: datetime | None = Field(None, description="关闭新签到的时刻，含宽限和迟到期；弱网保护单独计算")
    notify_on_start: bool = True
    start_notified_at: datetime | None = None
    target_count: int = 0
    signed_count: int = 0
    link: str = ""


class CheckinListResponse(BaseModel):
    total: int
    items: list[CheckinListItem]


class CheckinDetailResponse(CheckinListItem):
    scope_label: str = Field("", description="范围标记（全班/团员/班委等；事后移出人员后改为剩余 N 人）")
    remark: str = ""
    require_photo: bool = False
    camera_only: bool = True
    location: CheckinLocationResponse | None = None
    created_by_no: str = ""
    closed_at: datetime | None = None
    finalized_at: datetime | None = None
    can_extend: bool = Field(False, description="正常时段内是否允许延长")
    # 结算生成的考勤记录；详情里改状态走考勤明细的接口
    attendance_record_id: int | None = None
    targets: list[CheckinTargetResponse] = Field(default_factory=list)


class CheckinPublicResponse(BaseModel):
    """公开信息页看到的全部内容

    游客也拿得到标题、备注、地点和时间；`is_login / is_target / can_sign`
    决定页面上显示哪一句提示。`my_distance_m` 只对登录的目标本人有意义。
    """
    code: str
    mode: str = "fixed"
    qr_interval: int = 30
    title: str
    remark: str = ""
    status: str
    created_by_name: str = ""
    created_at: datetime | None = None
    # 为空 = 老数据（发布即可签）
    start_at: datetime | None = None
    end_at: datetime
    grace_minutes: int = 0
    late_minutes: int = 0
    present_until: datetime | None = Field(None, description="记到的截止边界（含配置宽限）；提前结束时为提前结束时刻")
    close_at: datetime | None = Field(None, description="关闭新签到的时刻，含宽限和迟到期；弱网保护单独计算")
    require_photo: bool = False
    # 只有 require_photo 才有意义：前端据此决定是「拍照」还是「选图」
    camera_only: bool = True
    location: CheckinLocationResponse | None = None
    target_count: int = 0
    link: str = ""

    is_login: bool = False
    is_target: bool = False
    can_sign: bool = False
    # 已结束、但页面是截止前打开的：补签宽限到这一刻（进行中时为空）
    scan_required: bool = False
    grace_until: datetime | None = Field(None, description="已有进入凭证的弱网保护终点，与新增宽限期独立")
    signed_at: datetime | None = None
    arrival_at: datetime | None = Field(None, description="本次提交采用的有效进入或上传资格时间")
    my_status: str = Field("", description="本人最终考勤：present、late、leave、absent；人工更正优先，无记录时为空")
    sign_status: str = Field("", description="当前仍有效的资格对应 present 或 late，实际结果以提交响应为准")
    my_distance_m: int | None = None
    on_leave: bool = False


class CheckinClaim(BaseModel):
    token: str = Field(..., min_length=1, max_length=512)


class CheckinQrResponse(BaseModel):
    remark: str = ""
    end_at: datetime
    present_until: datetime
    close_at: datetime
    require_photo: bool = False
    camera_only: bool = True
    location: CheckinLocationResponse | None = None
    status: str
    link: str = ""
    server_time: float
    refresh_at: float | None = None
    expires_at: float | None = None
    signed_count: int = 0
    target_count: int = 0
    title: str
    interval: int
