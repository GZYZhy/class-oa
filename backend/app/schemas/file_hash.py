from pydantic import BaseModel, Field


class FileHashResponse(BaseModel):
    """文件哈希：md5 / sha1 / sha256 + 字节数 + 原始文件名"""

    name: str = Field(..., description="原始文件名（下载时的显示名）")
    size: int = Field(..., description="文件字节数")
    md5: str = Field(..., description="MD5，32 位小写十六进制")
    sha1: str = Field(..., description="SHA-1，40 位小写十六进制")
    sha256: str = Field(..., description="SHA-256，64 位小写十六进制")
