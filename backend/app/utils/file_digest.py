"""文件哈希工具：只给下载时原字节不变的文件用

下发的 PDF 如果会带不可见水印（令牌含下载人和时间戳），同一个文件每次下载的
字节都不一样，哈希没有意义 —— 那种文件不提供哈希接口（抛出 400）。
"""

import hashlib
from pathlib import Path

from fastapi import HTTPException

from ..schemas.file_hash import FileHashResponse
from .media_type import guess_media_type
from .pdf_download import is_pdf

# 单次读取大小：附件上限 50MB，分块算，不把整个文件读进内存
_CHUNK_SIZE = 1024 * 1024

WATERMARKED_PDF_DETAIL = "该文件下载时会加水印，不提供固定哈希"


def ensure_stable_download(
    display_name: str,
    stored_name: str | None = None,
    media_type: str | None = None,
) -> None:
    """下载会动态打水印的 PDF 没有稳定哈希，直接拒绝"""
    mime = media_type or guess_media_type(display_name, stored_name)
    if is_pdf(display_name, mime) or is_pdf(stored_name, mime):
        raise HTTPException(status_code=400, detail=WATERMARKED_PDF_DETAIL)


def file_hash_payload(path: Path, name: str) -> FileHashResponse:
    """一遍流式读取，同时算出三种哈希；name 用下载时的原始显示名"""
    md5 = hashlib.md5()
    sha1 = hashlib.sha1()
    sha256 = hashlib.sha256()
    size = 0
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(_CHUNK_SIZE)
            if not chunk:
                break
            size += len(chunk)
            md5.update(chunk)
            sha1.update(chunk)
            sha256.update(chunk)
    return FileHashResponse(
        name=name,
        size=size,
        md5=md5.hexdigest(),
        sha1=sha1.hexdigest(),
        sha256=sha256.hexdigest(),
    )
