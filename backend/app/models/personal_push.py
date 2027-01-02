from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Integer, JSON, String

from ..database import Base


class PersonalPushBatch(Base):
    """管理员向个人空间单次下发文件的留样记录

    每次下发（单个文件 + 一组目标账号）存一条；文件本身按存盘名留在 PUSH_DIR，
    之后管理员可在系统管理里下载当时下发的原件留样。
    """

    __tablename__ = "personal_push_batches"

    id = Column(Integer, primary_key=True, index=True)
    file_name = Column(String(200), nullable=False, comment="留样文件在服务器上的存盘名")
    original_name = Column(String(255), nullable=False, comment="下发时的文件名")
    size = Column(Integer, nullable=False, default=0, comment="文件字节数")
    target_dir = Column(
        String(200), nullable=False, default="下发文件", comment="个人空间内的目标目录"
    )
    created_by_no = Column(String(20), nullable=False, index=True, comment="操作管理员账号")
    created_by_name = Column(String(50), nullable=False, default="", comment="操作人姓名快照")
    notified = Column(Boolean, nullable=False, default=False, comment="是否发送了通知")
    success_count = Column(Integer, nullable=False, default=0, comment="成功账号数")
    failure_count = Column(Integer, nullable=False, default=0, comment="失败账号数")
    results = Column(JSON, nullable=True, default=list, comment="逐账号结果快照")
    created_at = Column(DateTime, default=datetime.now, index=True, comment="下发时间")
