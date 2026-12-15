"""考勤记录相关 schema"""

from datetime import date, datetime

from .schedule import ScheduleOccurrenceRef

from pydantic import BaseModel, Field

# 上报点名时只收这三种。**late（迟到）不在里面**：它只能由班委/管理员事后在
# 明细里手动标记（AttendanceItemUpdate），不能由点名流程顺手写进去 ——
# 点名的界面本来也只有「到 / 无应答」两个键。
STATUS_PATTERN = "^(present|absent|leave)$"

# 事后改状态时多一个迟到。与 STATUS_PATTERN 分开，才能保证「只能手动标记」
ALL_STATUS_PATTERN = "^(present|absent|leave|late)$"


class AttendanceItemIn(BaseModel):
    """上报时某人的状态"""
    student_no: str = Field(..., max_length=20, description="学号")
    name: str = Field("", max_length=50, description="姓名")
    status: str = Field(..., pattern=STATUS_PATTERN, description="present/absent/leave")


class AttendanceCreate(BaseModel):
    """一次点名结束后上报"""
    schedule: ScheduleOccurrenceRef | None = Field(None, description="可选关联一条具体日程")
    scope: str = Field(..., max_length=10, description="点名范围：全班 / 男生 / 女生 / 共青团员")
    remark: str = Field("", max_length=200, description="本次点名标题，可空")
    records: list[AttendanceItemIn] = Field(..., min_length=1, description="被点到的每个人")


class AttendanceMerge(BaseModel):
    """补点：把「重点无应答」「重点全部」这一轮的结果并进同一场点名

    只带这一轮点到的人。后端按学号逐个覆盖 —— 同一个人后一轮的结果
    盖掉前一轮，没提到的人维持已有状态，不新增第二场记录。

    records 允许为空：补点时可能一个人都没点到，只把某个此前点到的人
    按「不涉及」删掉（见 removed），那也是合法的一次合并。
    """
    records: list[AttendanceItemIn] = Field(
        default_factory=list, description="这一轮点到的人"
    )
    # 「不涉及」挪出范围的人。第一轮点到过、补点时又说不涉及的，
    # 必须从明细里删掉，否则他会以旧状态留在这一场里，和「应到」对不上
    removed: list[str] = Field(default_factory=list, description="要从本场移除的学号")


class AttendanceItemResponse(BaseModel):
    student_no: str
    student_name: str
    status: str


class AttendanceRecordResponse(BaseModel):
    """列表和详情共用

    计数全部从明细现算，表里没有对应的列 —— 两者永远不会对不上。
    列表接口不带 items（只给计数），详情接口（GET /{record_id}）才带。
    """
    id: int
    call_date: date
    scope: str
    # 展示用的标准简语（全班/团员/班委/N人）；原始 scope 仍保留给日志和兼容调用
    scope_label: str = Field("", description="发起时确定的范围标记；仅在事后把某人移出范围时改成剩余 N 人，其余名单变化不重算")
    called_at: datetime | None = None
    operator_no: str = ""
    operator_name: str = ""
    remark: str = Field("", description="这次点名的一句话备注，空串 = 没写")

    total: int = Field(0, description="应到")
    present: int = 0
    # 迟到是「到」的子集：页面上的实到 = present + late
    late: int = Field(0, description="迟到（只能由班委/管理员手动标记）")
    leave: int = 0
    absent: int = 0

    items: list[AttendanceItemResponse] = Field(default_factory=list)


class AttendanceListResponse(BaseModel):
    """分页列表"""
    total: int
    items: list[AttendanceRecordResponse]


class FullAttendanceStudent(BaseModel):
    student_no: str
    name: str
    late_count: int = 0
    leave_count: int = 0


class FullAttendanceResponse(BaseModel):
    start_date: date | None = None
    end_date: date | None = None
    total_records: int = 0
    checked_students: int = 0
    items: list[FullAttendanceStudent] = Field(default_factory=list)


class AttendanceImportSessionPreview(BaseModel):
    key: str
    title: str
    occurred_at: datetime | None = Field(None, description="解析出的场次时间；仅日期默认18:00，未识别为空")


class AttendanceImportRowPreview(BaseModel):
    row: int
    student_no: str
    name: str
    values: dict[str, str]


class AttendanceImportPreviewResponse(BaseModel):
    token: str
    filename: str
    sheet_name: str
    sessions: list[AttendanceImportSessionPreview]
    rows: list[AttendanceImportRowPreview]
    warnings: list[str] = Field(default_factory=list)


class AttendanceImportSessionTime(BaseModel):
    key: str
    title: str | None = Field(None, max_length=200, description="预览阶段修改的场次名，不传则沿用原名")
    occurred_at: datetime


class AttendanceImportConfirm(BaseModel):
    token: str
    sessions: list[AttendanceImportSessionTime]


class AttendanceImportResult(BaseModel):
    records_created: int
    items_created: int
    skipped_sessions: int


class AttendanceOverviewItem(BaseModel):
    """点名与签到合在一张列表里的一行

    `type` 区分三种记录：attendance = 点名记录，import = Excel 导入，
    checkin = 签到。两边的字段放在同一个模型里，前端只按 type 取自己那几列。
    """
    type: str = Field(..., description="attendance / import / checkin")
    id: int
    date: date
    # 点名时刻；签到是截止或提前结束的时刻
    time: datetime | None = None
    # 点名的范围 / 签到的标题
    title: str = ""
    # 列表「范围」列用的标准简语：全班 / 团员 / 班委 / N人。
    # 点名的原始 scope 可能是「男生」「共青团员」，不直接拿去展示
    scope_label: str = ""
    operator_name: str = ""
    # 发起人学号：前端据此判断「删除 / 暂停 / 延长」这些写操作要不要显示。
    # 只读的明细、导出不看它
    operator_no: str = ""
    remark: str = ""

    # 点名记录的计数
    total: int = 0
    present: int = 0
    late: int = Field(0, description="迟到，实到 = present + late")
    leave: int = 0
    absent: int = 0

    # 签到的情况
    mode: str = "fixed"
    qr_interval: int = 30
    status: str = ""
    # 开始时间，可空（老签到没有这一列）
    start_at: datetime | None = None
    end_at: datetime | None = None
    grace_minutes: int = 0
    late_minutes: int = 0
    present_until: datetime | None = None
    close_at: datetime | None = None
    target_count: int = 0
    signed_count: int = 0
    link: str = ""
    # 分享弹窗重新打开时要显示备注和签到要求
    require_photo: bool = False
    location: dict | None = None


class AttendanceOverviewResponse(BaseModel):
    """点名与签到合并后的分页列表"""
    total: int
    items: list[AttendanceOverviewItem]


class MyAttendanceItem(BaseModel):
    """学生本人的一条考勤记录（点名或签到）

    只列「这次考勤里有我」的记录：点名看 attendance_items，
    签到看 checkin_targets；签到结算生成的考勤记录不另外再占一行。
    """
    type: str = Field(..., description="attendance / checkin")
    id: int
    occurred_at: datetime | None = None
    title: str = ""
    category: str = Field("", description="点名 / 签到")
    scope: str = Field("", description="全班 / 团员 / 班委 / N人")
    status: str = Field("", description="present/late/leave/absent/pending/unsigned")
    status_label: str = Field("", description="到 / 迟到 / 请假 / 无应答 / 未签到 / 未开始")


class MyAttendanceListResponse(BaseModel):
    total: int
    items: list[MyAttendanceItem]


class AttendanceItemUpdate(BaseModel):
    """改某人状态。**这里是产生「迟到」的唯一入口**（班委/管理员手动标记）"""
    status: str = Field(..., pattern=ALL_STATUS_PATTERN)


class AttendanceRemarkUpdate(BaseModel):
    """写某次点名的备注

    整条替换：传什么存什么，传空串（或只传空格）就是把这段备注清掉 ——
    不另设「删除备注」的接口，空即没有。
    """
    remark: str = Field("", max_length=200, description="备注，空串表示清掉")


class AttendanceBatchDelete(BaseModel):
    """批量删除勾选的记录：点名和签到分两组传

    两类记录的 id 各自独立（都从 1 开始），不能混在一个数组里。
    """
    record_ids: list[int] = Field(default_factory=list, description="考勤记录 id")
    checkin_ids: list[int] = Field(default_factory=list, description="签到 id")
