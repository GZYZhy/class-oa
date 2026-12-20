"""给上传的裸 PDF 成品追加末页校验码，不改原件内容或加印页码。"""
import io

import pymupdf
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics

from .pdf_kit import _font

RESULT_CODE_SIZE = 6.5
RESULT_CODE_GRAY = 176 / 255
RESULT_CODE_MARGIN = 5 * 72 / 25.4  # 5 毫米，留在普通打印机较稳妥的范围内。


def stamp_result_check_code(data: bytes, code: str) -> bytes:
    with pymupdf.open(stream=data, filetype="pdf") as document:
        if document.needs_pass or not document.page_count:
            raise ValueError("成品 PDF 无法读取")
        page = document[-1]
        width, height = page.rect.width, page.rect.height
        rotation = page.rotation
        target = page.rect * page.derotation_matrix
        buffer = io.BytesIO()
        canvas = Canvas(buffer, pagesize=(width, height))
        font = _font()
        canvas.setFont(font, RESULT_CODE_SIZE)
        canvas.setFillColorRGB(RESULT_CODE_GRAY, RESULT_CODE_GRAY, RESULT_CODE_GRAY)
        baseline = RESULT_CODE_MARGIN + max(0, -pdfmetrics.getDescent(font, RESULT_CODE_SIZE))
        canvas.drawString(RESULT_CODE_MARGIN, baseline, code)
        canvas.save()
        with pymupdf.open(stream=buffer.getvalue(), filetype="pdf") as footer:
            # 位置按阅读方向计算，兼容横版、旋转页与自定义裁切框。
            page.set_rotation(0)
            page.show_pdf_page(target, footer, 0,
                               rotate=rotation, keep_proportion=False, overlay=True)
            page.set_rotation(rotation)
        return document.tobytes(garbage=3, deflate=True)
