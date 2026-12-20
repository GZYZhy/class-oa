"""PDF 下发的统一出口：只要是裸 PDF，就盖一层隐写水印再给出去

口径（用户定的）：系统直接发出去的 PDF 一律带水印，溯源时能说出「谁、何时、
取走的哪份文件」。例外是本来就公开的东西 —— 通知附件、资料下载、公开公告 ——
那些谁都拿得到，打水印没有溯源意义，白搭 CPU，所以根本不走这里。

水印是「不可见文本」（见 services/pdf_watermark_service）：肉眼看不出来，
但把 PDF 传回来就能提取出令牌。令牌里的来源段决定 file_id 指哪张表，
调用方务必传对 source，不然溯源会指到同号的别的文件上。
"""

import logging
from pathlib import Path
from urllib.parse import quote

from fastapi.responses import FileResponse, Response

from ..services.pdf_watermark_service import add_invisible_watermark

logger = logging.getLogger(__name__)

PDF_MEDIA_TYPE = "application/pdf"


def is_pdf(filename: str | None, media_type: str | None = None) -> bool:
    """是不是 PDF：后缀和媒体类型认一个就行

    学生传上来的东西后缀五花八门（有的 .pdf 大小写混着写，有的根本没有后缀、
    靠 media_type 才认得出），两个条件取并集最省事
    """
    if media_type == PDF_MEDIA_TYPE:
        return True
    return (filename or "").lower().endswith(".pdf")


def watermark_pdf_bytes(data: bytes, token: str) -> bytes:
    """打水印；失败就把原字节原样还回去

    打水印只是加一层溯源，不该成为下载的前置条件：文件本身坏了、或者哪天
    PyMuPDF 认不出这一份，都不能拦着人拿材料。少一条线索可以接受，500 不行。
    """
    try:
        return add_invisible_watermark(data, token)
    except Exception:  # noqa: BLE001 —— 故意兜住，见上面的注释
        logger.warning("PDF 打水印失败，按原文件下发", exc_info=True)
        return data


def watermarked_download_response(
    file_path: Path,
    *,
    media_type: str,
    filename: str,
    token: str,
    disposition: str = "attachment",
    pdf_content: bytes | None = None,
) -> Response:
    """是 PDF 就盖水印后自己造 Response，不是 PDF 就走 FileResponse

    PDF 这一支要手写 Content-Disposition：HTTP 头只装得下 latin-1，中文名
    塞进 filename="..." 会当场 UnicodeEncodeError，必须写成 RFC 5987 的
    filename*=utf-8''百分号编码形式（announcements.py 那边踩过这个坑）。
    """
    if not is_pdf(filename, media_type):
        return FileResponse(
            str(file_path),
            media_type=media_type,
            filename=filename,
            content_disposition_type=disposition,
        )

    marked = watermark_pdf_bytes(pdf_content if pdf_content is not None else file_path.read_bytes(), token)
    return Response(
        content=marked,
        media_type=PDF_MEDIA_TYPE,
        headers={
            "Content-Disposition": (
                f"{disposition}; filename*=utf-8''{quote(filename, safe='')}"
            ),
            "Content-Length": str(len(marked)),
            # 每份都带不同人、不同时刻的令牌，缓存下来等于把别人的水印发给下一个人
            "Cache-Control": "no-store",
        },
    )
