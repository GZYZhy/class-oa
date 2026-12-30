"""用独立解析器读取测试 PDF 的正文、样式和页面坐标。"""

from functools import cached_property
from io import BytesIO
from itertools import groupby
from math import hypot
from typing import NamedTuple

import pdfplumber
from reportlab.pdfgen.canvas import Canvas


class Rect(NamedTuple):
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self):
        return self.x1 - self.x0

    @property
    def height(self):
        return self.y1 - self.y0

    def intersects(self, other):
        return (
            max(self.x0, other.x0) < min(self.x1, other.x1)
            and max(self.y0, other.y0) < min(self.y1, other.y1)
        )


def _bounds(objects):
    return Rect(
        min(obj["x0"] for obj in objects),
        min(obj["top"] for obj in objects),
        max(obj["x1"] for obj in objects),
        max(obj["bottom"] for obj in objects),
    )


def _style(char):
    color = char["non_stroking_color"]
    if isinstance(color, (int, float)):
        color = (color,) * 3
    if isinstance(color, tuple) and len(color) == 1:
        color *= 3
    rgb = bytes(round(part * 255) for part in color) if color and len(color) == 3 else b'\0' * 3
    return char["fontname"].split("+")[-1], round(char["size"], 3), int.from_bytes(rgb, "big")


def _continues_line(previous, current):
    a, b, _, _, x, y = previous["matrix"]
    current_x, current_y = current["matrix"][4:]
    dx, dy = current_x - x, current_y - y
    length = hypot(a, b)
    if not length:
        return False

    cross = (a * dy - b * dx) / length
    advance = (a * dx + b * dy) / length
    spacing = advance - previous["adv"] * length
    return abs(cross) <= 2 and advance >= -0.5 and spacing <= 6


class PdfPage:
    def __init__(self, page):
        self._page = page

    @property
    def rect(self):
        return Rect(*self._page.bbox)

    @property
    def cropbox(self):
        return Rect(*self._page.cropbox)

    def get_text(self):
        return "\n".join("".join(span["text"] for span in line["spans"]) for line in self.text_lines)

    def search_for(self, text):
        return [
            _bounds([match])
            for match in self._page.search(text, regex=False, x_tolerance=3)
        ]

    @cached_property
    def text_lines(self):
        rows = []
        previous = None
        # 同字轻微错位叠印用于加粗。沿文字矩阵投影也能识别斜章的一行字。
        for char in self._page.dedupe_chars(tolerance=0.25).chars:
            if previous is None or not _continues_line(previous, char):
                rows.append([])
            rows[-1].append(char)
            previous = char

        lines = []
        for chars in rows:
            spans = []
            for (font, size, color), group in groupby(chars, key=_style):
                items = list(group)
                spans.append({
                    "text": "".join(c["text"] for c in items),
                    "font": font, "size": size, "color": color, "bbox": _bounds(items),
                })
            lines.append({"spans": spans, "bbox": _bounds(chars)})
        return lines

    def text_boxes(self):
        return [_bounds([char]) for char in self._page.chars if char["text"].strip()]

    def get_image_info(self):
        return [
            {"bbox": _bounds([image]), "width": image["srcsize"][0], "height": image["srcsize"][1]}
            for image in self._page.images
        ]

    def image_data(self):
        return [image["stream"].get_data() for image in self._page.images]

    @property
    def drawing_lines(self):
        return [
            (line["x0"], line["top"], line["x1"], line["bottom"], line["linewidth"])
            for line in self._page.lines
        ]


class PdfDocument:
    def __init__(self, data):
        self._document = pdfplumber.open(BytesIO(data))

    @cached_property
    def pages(self):
        return [PdfPage(page) for page in self._document.pages]

    def __getitem__(self, index):
        return self.pages[index]

    def __len__(self):
        return len(self.pages)

    @property
    def page_count(self):
        return len(self)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self._document.close()


def read_pdf(data):
    return PdfDocument(data)


def make_pdf(text="", *, pagesize=(595, 842), position=(72, 72)):
    out = BytesIO()
    canvas = Canvas(out, pagesize=pagesize)
    if text:
        canvas.drawString(position[0], pagesize[1] - position[1], text)
    canvas.showPage()
    canvas.save()
    return out.getvalue()
