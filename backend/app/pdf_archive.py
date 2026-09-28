"""历史版本使用的 PDF 读写与检查。"""

from collections import namedtuple
from functools import cached_property
from io import BytesIO
from itertools import groupby
from math import hypot
from typing import NamedTuple

import pdfplumber
from reportlab.pdfgen.canvas import Canvas


class Rect(namedtuple("Rect", "x0 y0 x1 y1")):
    __slots__ = ()

    def __new__(cls, x0, y0=None, x1=None, y1=None):
        return tuple.__new__(cls, x0 if y0 is None else (x0, y0, x1, y1))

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

# 历史快照中旧调用约定使用的 PDF 读写接口。
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, RectangleObject, TextStringObject
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont


class Point(NamedTuple):
    x: float
    y: float


def Matrix(angle):
    return angle


class ArchivePage:
    def __init__(self, doc, index):
        self.doc = doc
        self.index = index

    @property
    def _pdf(self):
        return self.doc._writer.pages[self.index]

    @property
    def rotation(self):
        return self._pdf.rotation

    @property
    def rect(self):
        width, height = float(self._pdf.cropbox.width), float(self._pdf.cropbox.height)
        if self.rotation % 180:
            width, height = height, width
        return Rect(0, 0, width, height)

    def set_rotation(self, value):
        self._pdf.rotation = value % 360

    def set_cropbox(self, box):
        top = float(self._pdf.mediabox.top)
        self._pdf.cropbox = RectangleObject((box.x0, top - box.y1, box.x1, top - box.y0))

    def insert_font(self, fontname, fontfile):
        pdfmetrics.registerFont(TTFont(fontname, fontfile))

    def _draw(self, draw):
        box = self._pdf.cropbox
        left, bottom, right, top = map(float, box)
        rect = self.rect
        output = BytesIO()
        canvas = Canvas(output, pagesize=(rect.width, rect.height))
        draw(canvas, rect.height)
        canvas.showPage()
        canvas.save()
        layer = PdfReader(output).pages[0]
        matrix = {
            90: (0, 1, -1, 0, right, bottom),
            180: (-1, 0, 0, -1, right, top),
            270: (0, -1, 1, 0, left, top),
        }.get(self.rotation, (1, 0, 0, 1, left, bottom))
        self._pdf.merge_transformed_page(layer, matrix)
        self.doc._changed()

    def insert_text(
        self, point, text, fontsize=11, fontname="helv", fontfile=None,
        render_mode=0, color=(0, 0, 0), lineheight=None, fill_opacity=1, morph=None,
    ):
        if fontfile:
            self.insert_font(fontname, fontfile)
        fontname = "Helvetica" if fontname == "helv" else fontname
        x, y = point

        def draw(canvas, height):
            canvas.setFillColorRGB(*color)
            if fill_opacity != 1:
                canvas.setFillAlpha(fill_opacity)
            if morph:
                (center_x, center_y), angle = morph
                canvas.translate(center_x, height - center_y)
                canvas.rotate(angle)
                canvas.translate(-center_x, center_y - height)
            pen = canvas.beginText(x, height - y)
            pen.setFont(fontname, fontsize)
            pen.setTextRenderMode(render_mode)
            pen.setLeading(lineheight if lineheight is not None else fontsize * 1.2)
            for line in text.splitlines():
                pen.textLine(line)
            canvas.drawText(pen)

        self._draw(draw)

    def insert_image(self, rect, stream=None, filename=None):
        image = ImageReader(BytesIO(stream) if stream is not None else filename)
        self._draw(lambda canvas, height: canvas.drawImage(
            image, rect.x0, height - rect.y1, rect.width, rect.height, mask="auto",
        ))

    def show_pdf_page(self, box, source, index, rotate=0, **_):
        page = source._writer.pages[index]
        left, bottom, right, top = map(float, self._pdf.cropbox)
        matrix = {
            90: (0, 1, -1, 0, right, bottom),
            180: (-1, 0, 0, -1, right, top),
            270: (0, -1, 1, 0, left, top),
        }.get(rotate, (1, 0, 0, 1, left, bottom))
        self._pdf.merge_transformed_page(page, matrix)
        self.doc._changed()

    @property
    def view(self):
        return self.doc._view()[self.index]

    def get_text(self, output="text"):
        if output == "blocks":
            return [line["bbox"] for line in self.view.text_lines]
        if output == "dict":
            blocks = [{"type": 0, "lines": [line], "bbox": line["bbox"]} for line in self.view.text_lines]
            blocks.extend({"type": 1, **image} for image in self.get_image_info())
            return {"blocks": blocks}
        return self.view.get_text()

    def search_for(self, text):
        return self.view.search_for(text)

    def get_drawings(self):
        return [
            {"items": [("l", Point(x0, y0), Point(x1, y1))], "width": width}
            for x0, y0, x1, y1, width in self.view.drawing_lines
        ]

    def get_image_info(self, xrefs=False):
        items = self.view.get_image_info()
        if xrefs:
            for index, info in enumerate(items):
                info["xref"] = (self.index, index)
        return items

    def get_images(self):
        return [((self.index, index),) for index in range(len(self.get_image_info()))]

    def get_image_rects(self, item):
        return [self.get_image_info()[item[1]]["bbox"]]

    def get_fonts(self, **_):
        resources = self._pdf["/Resources"].get("/Font", {})
        result = []
        for ref in resources.values():
            font = ref.get_object()
            subtype = str(font.get("/Subtype", "")).lstrip("/")
            leaf = font.get("/DescendantFonts", [font])[0].get_object()
            descriptor = leaf.get("/FontDescriptor")
            embedded = descriptor and any(
                key in descriptor.get_object() for key in ("/FontFile", "/FontFile2", "/FontFile3")
            )
            result.append((0, "ttf" if embedded else "n/a", subtype))
        return result


class ArchiveDocument:
    def __init__(self, stream=None):
        self._reader = PdfReader(BytesIO(stream)) if stream is not None else None
        self.needs_pass = bool(self._reader and self._reader.is_encrypted)
        self._writer = PdfWriter(clone_from=self._reader) if self._reader and not self.needs_pass else PdfWriter()
        self._inspector = PdfDocument(stream) if stream is not None and not self.needs_pass else None

    def __getitem__(self, index):
        if not -len(self) <= index < len(self):
            raise IndexError(index)
        return ArchivePage(self, index % len(self))

    def __len__(self):
        return len(self._writer.pages)

    @property
    def page_count(self):
        return len(self)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _changed(self):
        self.close()

    def _view(self):
        if self._inspector is None:
            self._inspector = PdfDocument(self.tobytes())
        return self._inspector

    def close(self):
        if self._inspector is not None:
            self._inspector._document.close()
            self._inspector = None

    def new_page(self, width=595, height=842):
        self._writer.add_blank_page(width=width, height=height)
        self._changed()
        return self[-1]

    @property
    def metadata(self):
        info = self._writer.metadata or {}
        return {key[1:].lower(): value for key, value in info.items()}

    def set_metadata(self, data):
        self._writer.add_metadata({"/" + key.title(): value for key, value in data.items()})

    def get_xml_metadata(self):
        return self._writer.xmp_metadata.stream.get_data().decode() if self._writer.xmp_metadata else ""

    def set_xml_metadata(self, data):
        self._writer.xmp_metadata = data.encode()

    def pdf_catalog(self):
        return 0

    def xref_set_key(self, _, name, value):
        self._writer.root_object[NameObject("/" + name)] = TextStringObject(value[1:-1])

    def xref_get_key(self, _, name):
        return "string", str(self._writer.root_object.get("/" + name, ""))

    def extract_image(self, item):
        page, index = item
        return {"image": self._view()[page].image_data()[index]}

    def subset_fonts(self):
        # ReportLab 在生成叠加页时已经按需嵌入字体。
        pass

    def tobytes(self, **_):
        out = BytesIO()
        self._writer.write(out)
        return out.getvalue()

    def save(self, target, **_):
        self._writer.write(target)


def open(stream=None, filetype=None):
    return ArchiveDocument(stream)
