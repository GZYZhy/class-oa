"""按阅读方向向 PDF 页面叠加 ReportLab 生成的内容。"""

import io
from collections.abc import Callable, Iterable

from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.generic import NameObject
from reportlab.pdfgen.canvas import Canvas


def open_pdf_for_overlay(data: bytes) -> PdfWriter:
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted or not reader.pages:
        raise ValueError("PDF 已加密或没有可用页面")
    return PdfWriter(clone_from=reader)


def merge_overlay(pages: Iterable[PageObject], draw: Callable[[Canvas, float, float], None]) -> None:
    overlays: dict[tuple[float, float], PageObject] = {}
    for page in pages:
        box = page.cropbox
        left, bottom = map(float, box.lower_left)
        right, top = map(float, box.upper_right)
        unit = float(page.user_unit)
        width, height = (right - left) * unit, (top - bottom) * unit
        rotation = page.rotation % 360
        if rotation in (90, 270):
            width, height = height, width
        if width <= 0 or height <= 0:
            raise ValueError("PDF 页面尺寸无效")

        # 只变换叠加层，原页的旋转、裁切框和批注位置沿用原值。
        scale = 1 / unit
        matrix = {
            90: (0, scale, -scale, 0, right, bottom),
            180: (-scale, 0, 0, -scale, right, top),
            270: (0, -scale, scale, 0, left, top),
        }.get(rotation, (scale, 0, 0, scale, left, bottom))
        size = (width, height)
        if size not in overlays:
            buffer = io.BytesIO()
            canvas = Canvas(buffer, pagesize=size)
            draw(canvas, width, height)
            canvas.save()
            overlays[size] = PdfReader(io.BytesIO(buffer.getvalue())).pages[0]

        # 多页可能共用同一个内容流。先给待盖章页面独立的流，避免改到其它页。
        contents = page.get_contents()
        if contents is not None:
            page[NameObject("/Contents")] = contents
        page.merge_transformed_page(overlays[size], matrix)
        page.compress_content_streams()


def write_pdf(writer: PdfWriter) -> bytes:
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()
