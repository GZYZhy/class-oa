from datetime import datetime

from sqlalchemy import Column, DateTime, Integer, String, Text, UniqueConstraint

from ..database import Base


class MaterialVersion(Base):
    """材料的内容版本快照（办件成品及考勤签字记录）

    每个版本只存一份很小的字段快照，用来在旧校验码查到时对比当前内容、生成修改摘要；
    不存签字图，也不存 PDF —— 需要看材料时按当前数据现画。
    同一个 (kind, record_id, version) 只会有一条，首次生成该版本时写入。
    """
    __tablename__ = "material_versions"

    id = Column(Integer, primary_key=True, index=True)
    kind = Column(String(20), nullable=False, index=True, comment="leave_form / ev_pass_form / ev_promise / certificate_result / submission_result / attendance_sheet / checkin_sheet")
    record_id = Column(Integer, nullable=False, index=True, comment="对应办件记录 id")
    version = Column(Integer, nullable=False, comment="内容版本摘要（与校验码中的版本号一致）")
    snapshot = Column(Text, nullable=False, comment="生成时的内容快照 JSON")
    created_at = Column(DateTime, default=datetime.now, comment="首次记录该版本的时间")

    __table_args__ = (
        UniqueConstraint("kind", "record_id", "version", name="uq_material_versions_version"),
    )
