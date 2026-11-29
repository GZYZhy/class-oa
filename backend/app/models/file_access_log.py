from datetime import datetime

from sqlalchemy import Column, Integer, String, DateTime, Index

from ..database import Base


class FileAccessLog(Base):
    """文件访问日志：记录谁在什么时候查看/下载了哪个公开文件

    独立于 operation_logs，原因：
    1. operation_logs 的设计原则是「只记内容变更，不记查询」
    2. 查看是高频动作，混进去会把操作日志冲没
    3. 需要独立的筛选维度（按文件、按动作类型）
    4. 审计记录不应被「清空日志」操作抹掉

    **但它有保留期**（30 天，见 services/log_service.py）：这条链路记的是
    「谁看了哪个公开文件」，用于水印溯源和排查，不是需要永久留档的台账。
    过了保留期自行清理；所记的那个文件被删除时，记录也跟着删。
    """
    __tablename__ = "file_access_logs"

    id = Column(Integer, primary_key=True, index=True)
    # 用 Python 端时间而不是 func.now()：SQLite 的 CURRENT_TIMESTAMP 是 UTC，
    # 会比北京时间早 8 小时（容器和宿主机都已设 TZ=Asia/Shanghai）
    created_at = Column(DateTime, default=datetime.now, index=True, comment="访问时间")
    user_no = Column(String(20), index=True, comment="访问人学号")
    user_name = Column(String(50), comment="访问人姓名")
    # 记的是哪一类文件。几种来源的 id 各自从 1 编号、必然撞号，光看 file_id
    # 分不清是公告还是某场投票的计票报告 —— 删公告时按 file_id 清日志就会
    # 连同时号的投票记录一起删掉，所以必须带上这一列
    source = Column(
        String(20), default="announcement", index=True,
        comment="来源：announcement / poll_tally / poll_ballot",
    )
    # 公告文件是 announcement.id，计票报告和选票压缩包是 polls.id
    file_id = Column(Integer, index=True, comment="文件 ID（按 source 决定是哪张表的主键）")
    # 冗余存一份标题：列表页显示标题不用回头 join 公告表，公告后来改了名
    # 也不影响这条历史记录（它记的是「当时取的是哪份」）。
    # 注意别指望它来给已删除的文件留底：文件被删时这条记录本身也会被删
    # （见 services/log_service.delete_file_access_logs）
    file_title = Column(String(200), comment="文件标题")
    action = Column(String(20), index=True, comment="动作：view / download")
    ip = Column(String(45), nullable=True, comment="客户端 IP")

    __table_args__ = (
        # 常用联合查询：按人 + 动作、按文件 + 动作
        Index("ix_file_access_user_action", "user_no", "action"),
        Index("ix_file_access_file_action", "file_id", "action"),
    )
