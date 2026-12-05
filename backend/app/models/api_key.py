"""对外接口的密钥（给脚本、班委的小工具用）

为什么不复用账号会话：调用方可能是一个脚本或第三方工具，不该为了调两个接口
就持有一个能登录网页的会话。密钥只对「水印溯源、材料校验」这两件事有效，
丢了停用即可，不牵连登录。

**库里不存明文**：只存 sha256。库被拿走也拿不到能用的密钥（和「口令不落库」
是同一条道理）。明文只在创建那一刻返回一次，之后列表里只剩前缀。
"""
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Integer, String, text

from ..database import Base


class ApiKey(Base):
    """一把密钥"""

    __tablename__ = "api_keys"

    id = Column(Integer, primary_key=True)
    # 备注名：同一个人可能有好几把（笔记本上的脚本、服务器上的定时任务），
    # 出问题时要能一眼认出是哪个
    name = Column(String(50), nullable=False, default="", server_default=text("('')"))
    prefix = Column(
        String(12), nullable=False, index=True, comment="明文前缀，列表里认人用",
    )
    key_hash = Column(
        String(64), nullable=False, unique=True, index=True, comment="sha256(明文)",
    )
    owner_no = Column(
        String(20), nullable=False, index=True, comment="签发对象学号",
    )
    owner_name = Column(String(50), default="", server_default=text("('')"))
    enabled = Column(
        Boolean, nullable=False, default=True, server_default=text("1"),
        comment="停用后立刻失效（每次调用都查一次，不看缓存）",
    )
    created_at = Column(DateTime, default=datetime.now)
    last_used_at = Column(DateTime, comment="最后一次调用时间，久未使用的可以回收")


class ApiKeySettings(Base):
    """密钥的调用频率设置（单行表，id 恒为 1）

    为什么只有一个数值：用户口径是「每把密钥每分钟 N 次」—— 计数是按密钥各算
    各的，但上限统一一个值，后台改一次全部生效。要给某把密钥单独放宽的话，
    再在这里加一张按 key 覆盖的表也不迟。
    """

    __tablename__ = "api_key_settings"

    id = Column(Integer, primary_key=True)
    rpm_limit = Column(
        Integer, nullable=False, default=60, server_default=text("60"),
        comment="每把密钥每分钟最多调用次数",
    )
