"""给上传的裸 PDF 成品追加末页校验码，不改原件内容或加印页码。"""
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics

from .pdf_kit import _font
from .pdf_overlay import merge_overlay, open_pdf_for_overlay, write_pdf

RESULT_CODE_SIZE = 7.0
RESULT_CODE_GRAY = 176 / 255
RESULT_CODE_MARGIN = 6 * 72 / 25.4  # 距左边、下边各 6 毫米。


def stamp_result_check_code(data: bytes, code: str) -> bytes:
    def draw(canvas: Canvas, _width: float, _height: float) -> None:
        font = _font()
        canvas.setFont(font, RESULT_CODE_SIZE)
        canvas.setFillColorRGB(RESULT_CODE_GRAY, RESULT_CODE_GRAY, RESULT_CODE_GRAY)
        baseline = RESULT_CODE_MARGIN + max(0, -pdfmetrics.getDescent(font, RESULT_CODE_SIZE))
        canvas.drawString(RESULT_CODE_MARGIN, baseline, code)

    writer = open_pdf_for_overlay(data)
    merge_overlay([writer.pages[-1]], draw)
    return write_pdf(writer)
