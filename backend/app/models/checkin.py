"""签到式点名模型

和「考勤记录」是两回事：这里存的是**签到会话本身**（谁发的、截止到什么时候、
要求什么），结算之后才生成一条普通的 `AttendanceRecord` + `AttendanceItem`。
学生端的签到结果挂在 `CheckinTarget` 上，一人一行。
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    String,
    UniqueConstraint,
    text,
)

from ..database import Base


class Checkin(Base):
    """一次签到

    `code` 是链接里的随机串，公开信息页只认它 —— 不知道 code 就打不开，
    也就不需要把签到做成「登录后按 id 猜」的接口。
    """
    __tablename__ = "checkins"

    id = Column(Integer, primary_key=True, index=True)

    # 12 位 URL 安全随机串。唯一索引兜底：理论上撞了也插不进去
    code = Column(String(32), unique=True, index=True, comment="链接里的随机码")

    mode = Column(String(20), nullable=False, default="fixed", server_default=text("'fixed'"))
    scope_label_snapshot = Column(String(20), nullable=True, comment="发起时确定的范围标记，之后不重算")
    qr_interval = Column(Integer, nullable=False, default=30, server_default=text("30"))
    qr_version = Column(Integer, nullable=False, default=1, server_default=text("1"))
    title = Column(String(100), comment="标题")
    remark = Column(String(500), default="", comment="备注，空串 = 没写")

    created_by_no = Column(String(20), comment="发布人学号")
    created_by_name = Column(String(50), comment="发布人姓名（快照）")
    created_at = Column(DateTime, default=datetime.now, comment="发布时间")

    # 可空 = 老数据：发布即可签。新发布的签到总会填上，支持「到点才开始」
    start_at = Column(DateTime, index=True, comment="开始时间，可空 = 发布即可签")
    end_at = Column(DateTime, index=True, comment="截止时间")
    grace_minutes = Column(Integer, nullable=False, default=0, server_default=text("0"), comment="截止后的宽限分钟，仍记到")
    late_minutes = Column(Integer, nullable=False, default=0, server_default=text("0"), comment="宽限后的迟到分钟")
    # 是否在开始时刻提醒范围内的人。老版本是发布即发站内信，升级时由迁移
    # 把已有签到标成「已提醒」，不会补发；新发布默认开启，可关掉。
    notify_on_start = Column(
        Boolean, nullable=False, default=True, server_default=text("1"),
        comment="到开始时间是否提醒范围内的人",
    )
    start_notified_at = Column(
        DateTime, nullable=True, comment="开始提醒已发送的时刻，空=还没发",
    )
    closed_at = Column(DateTime, comment="提前结束的时刻，可空")
    # 「暂停」不是结束：只是暂时不收签到，恢复后还能继续签。
    # 暂停期间到了截止时间照样自动结束并结算（状态判断里 end_at 排在它前面）。
    paused_at = Column(DateTime, nullable=True, comment="暂停的时刻，空=没暂停")

    require_photo = Column(Boolean, default=False, comment="是否要求上传一张照片")
    # 要求照片时，默认还必须现场拍（相册里的图和文件都挡掉）。手机端走
    # input[capture]，电脑端调摄像头；关掉就退回普通的「选图片」
    camera_only = Column(
        Boolean, nullable=False, default=True, server_default=text("1"),
        comment="照片是否只能现场拍摄",
    )

    # 地点四件套：有坐标才算要求定位，只填地点名不算
    lat = Column(Float, comment="签到地点纬度（GCJ-02）")
    lng = Column(Float, comment="签到地点经度（GCJ-02）")
    radius_m = Column(Integer, comment="允许的偏移范围（米）")
    location_name = Column(String(200), default="", comment="地点名称（可手填）")

    finalized_at = Column(DateTime, index=True, comment="结算时刻，可空")
    arrived_notified_at = Column(DateTime, nullable=True, comment="应到人员到齐通知已发送时刻，空=未发")
    ended_notified_at = Column(DateTime, nullable=True, comment="自然结束通知已发送时刻，空=未发")
    # 结算生成的考勤记录。删除考勤时要靠它拦住「删了记录、签到还指着它」的情况
    attendance_record_id = Column(Integer, index=True, comment="结算生成的考勤记录 ID")


class CheckinTarget(Base):
    """某次签到里被点名到的一个人

    `student_name` 冗余存一份：学生改名或毕业删档后，历史签到还读得懂
    （与 AttendanceItem / LeaveRequest 同一口径）。
    """
    __tablename__ = "checkin_targets"
    __table_args__ = (
        # 同一场签到里一个人只能有一行：否则重复签到会插出第二条
        UniqueConstraint("checkin_id", "student_no", name="uq_checkin_target"),
    )

    id = Column(Integer, primary_key=True, index=True)
    checkin_id = Column(Integer, index=True, comment="所属签到 ID")

    student_no = Column(String(20), index=True, comment="学号")
    student_name = Column(String(50), comment="姓名（快照）")

    signed_at = Column(DateTime, comment="签到时刻，空 = 还没签")
    arrival_at = Column(DateTime, comment="本次签到采用的有效进入或上传开始时刻")
    attendance_status = Column(String(20), nullable=False, default="present", server_default=text("'present'"), comment="签到判定：present/late")
    lat = Column(Float, comment="签到时的纬度（GCJ-02）")
    lng = Column(Float, comment="签到时的经度（GCJ-02）")
    distance_m = Column(Integer, comment="离签到地点的距离（米）")
    photo_file = Column(String(100), comment="签到照片文件名（data/checkins 下）")
    ip = Column(String(64), comment="签到时的客户端 IP")


class CheckinReceipt(Base):
    """一次成功扫码的资格；游客登录后只能绑定一个账号。"""
    __tablename__ = "checkin_receipts"
    id = Column(String(64), primary_key=True)
    checkin_id = Column(Integer, index=True, nullable=False)
    student_no = Column(String(20), nullable=True)
    arrived_at = Column(DateTime, nullable=False)
