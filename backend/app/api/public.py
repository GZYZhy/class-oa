"""公开接口：仅供首页使用，只暴露最小必要字段，不含任何敏感信息"""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Student
from ..services.quote_service import get_quote
from ..services.site_stats_service import footer_stats
from sqlalchemy import func

router = APIRouter(prefix="/api/public", tags=["公开信息"])


class FooterStats(BaseModel):
    uptime_enabled: bool = Field(description="是否显示运行时长")
    visits_enabled: bool = Field(description="是否显示并记录访问次数")
    started_at: float | None = Field(description="管理员指定的启用时刻，Unix秒；未指定时为空")
    server_time: float = Field(description="服务端当前Unix秒，用于校准客户端时间")
    visits: int | None = Field(description="近31天按小时汇总的页面打开及业务请求次数；关闭时为空")


@router.get("/quote", summary="首页一言")
def quote():
    return get_quote()


@router.get("/summary", summary="首页公开摘要")
def summary(db: Session = Depends(get_db)):
    total = db.query(func.count(Student.id)).scalar()

    gender = dict(
        db.query(Student.gender, func.count(Student.id)).group_by(Student.gender).all()
    )
    political = dict(
        db.query(Student.political_status, func.count(Student.id))
        .group_by(Student.political_status)
        .all()
    )
    # 班委人数（职务非"无"）
    committee = (
        db.query(func.count(Student.id))
        .filter(Student.class_position.notin_(["无", ""]))
        .filter(Student.class_position.isnot(None))
        .scalar()
    )

    return {
        "total": total,
        "gender": gender,
        "political_status": political,
        "class_committee_count": committee,
    }


@router.get("/footer", response_model=FooterStats, summary="公开页脚配置与近31天访问次数")
def footer():
    """只读内存配置和统计；不计入访问量，无需登录。时间戳单位为秒。"""
    return footer_stats()


@router.post("/footer/visit", response_model=FooterStats, summary="记录一次页面打开并读取页脚统计")
def footer_visit():
    """页面打开及业务接口请求由中间件计数；不记录 IP、账号或访问明细。

    不代表独立访客数。关闭访问开关时不新增计数，仍返回公开页脚配置。
    """
    return footer_stats()
