"""上传成品：末页印字、逐文件码、下发一致、查询权限与移除后的处理。"""
import io
import json
import re
from zipfile import ZipFile
import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, RectangleObject
from reportlab.pdfgen.canvas import Canvas
from tests.pdf_inspection import read_pdf
from test_certificate_api import cp, FORM
from app.utils.document_result_pdf import stamp_result_check_code

CODE = re.compile(r"\b[CS][0-9A-Z]{3}-[0-9A-Z]{4}-[0-9A-Z]{4}\b")


def pdf(pages=3, rotation=0, cropped=False):
    original = io.BytesIO()
    canvas = Canvas(original, pagesize=(595, 842))
    for index in range(pages):
        canvas.drawString(72, 770, f"Original page {index + 1}")
        canvas.showPage()
    canvas.save()

    writer = PdfWriter(clone_from=PdfReader(original))
    if cropped:
        writer.pages[-1].cropbox = RectangleObject((20, 30, 575, 812))
    writer.pages[-1].rotate(rotation)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def read_code(data):
    with read_pdf(data) as document:
        assert all(not CODE.search(page.get_text()) for page in list(document)[:-1])
        codes = CODE.findall(document[-1].get_text())
        assert len(codes) == 1
        return codes[0]


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
@pytest.mark.parametrize("pages", [1, 3])
def test_footer_is_small_light_last_page_bottom_left(rotation, pages):
    code = "C000-1234-5678"
    with read_pdf(stamp_result_check_code(pdf(pages, rotation, True), code)) as document:
        assert len(document) == pages
        assert all(code not in page.get_text() for page in list(document)[:-1])
        page = document[-1]
        spans = [s for line in page.text_lines for s in line["spans"] if code in s["text"]]
        assert len(spans) == 1
        span = spans[0]
        assert span["size"] == pytest.approx(7.0, abs=.1)
        assert span["color"] == 0xB0B0B0
        visual = span["bbox"]
        assert 5 <= (visual.x0 - page.cropbox.x0) / 72 * 25.4 <= 7
        assert 5 <= (page.cropbox.y1 - visual.y1) / 72 * 25.4 <= 7
        assert all("第1页" not in p.get_text() and "共3页" not in p.get_text() for p in document)


def test_footer_only_changes_last_page_when_contents_are_shared():
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf(2))))
    writer.pages[1][NameObject("/Contents")] = writer.pages[0].raw_get("/Contents")
    source = io.BytesIO()
    writer.write(source)

    marked = stamp_result_check_code(source.getvalue(), "C000-1234-5678")
    with read_pdf(marked) as document:
        assert document[0].get_text().strip() == "Original page 1"
        assert "Original page 1" in document[1].get_text()
        assert "C000-1234-5678" in document[1].get_text()


@pytest.mark.parametrize("kind,endpoint", [("certificate", "certificates"), ("submission", "submissions")])
def test_pdf_codes_cover_download_zip_lookup_and_removal(cp, kind, endpoint):
    admin, student = cp.b.client, cp.applicant
    response = student.post(f"/api/{endpoint}", data=FORM)
    assert response.status_code == 200, response.text
    rid = response.json()["id"]
    base = f"/api/{endpoint}/{rid}"
    assert admin.post(base + "/accept").status_code == 200
    assert admin.post(base + "/approve").status_code == 200
    raw = pdf()
    archive = io.BytesIO()
    with ZipFile(archive, 'w') as bundle:
        bundle.writestr('原始材料.pdf', raw)
    response = admin.post(base + "/results", files=[
        ("files", ("第一份.pdf", raw, "application/pdf")),
        ("files", ("第二份.pdf", raw, "application/pdf")),
        ("files", ("整包.zip", archive.getvalue(), "application/zip")),
    ])
    assert response.status_code == 200, response.text
    preview = student.get(base + "/result/0")
    assert preview.status_code == 200, preview.text
    code = read_code(preview.content)
    assert code.startswith('C' if kind == 'certificate' else 'S')
    assert read_code(student.get(base + "/result/0?download=1").content) == code
    code2 = read_code(student.get(base + "/result/1").content)
    assert code2 != code
    assert student.get(base + "/result/2").content == archive.getvalue()
    with ZipFile(io.BytesIO(student.get(base + "/results/zip").content)) as bundle:
        assert read_code(bundle.read("第一份.pdf")) == code
        assert read_code(bundle.read("第二份.pdf")) == code2
        assert bundle.read("整包.zip") == archive.getvalue()
    lookup = admin.get("/api/admin/code-lookup", params={"code": code})
    assert lookup.status_code == 200, lookup.text
    data = lookup.json()
    assert data["kind"] == kind + "_result"
    assert data["pdf_available"] and not data["outdated"]
    assert '第一份.pdf' in data["title"]
    for suffix in ('', '/pdf'):
        assert cp.cm.get("/api/admin/code-lookup" + suffix, params={"code": code}).status_code == 403
    assert read_code(admin.get("/api/admin/code-lookup/pdf", params={"code": code}).content) == code
    exported = admin.get(f"/api/docket-exports/{kind}", params={"attachments": True})
    assert exported.status_code == 200, exported.text
    with ZipFile(io.BytesIO(exported.content)) as bundle:
        first = next(name for name in bundle.namelist() if name.endswith('_第一份.pdf'))
        assert read_code(bundle.read(first)) == code
    stored = cp.b.rows("SELECT results FROM certificate_requests WHERE id = ?", rid)[0][0]
    assert (cp.result_dir / json.loads(stored)[0]['file']).read_bytes() == raw
    assert admin.delete(base + "/result/0").status_code == 200
    removed = admin.get("/api/admin/code-lookup", params={"code": code}).json()
    assert removed["outdated"] and not removed["pdf_available"]
    assert admin.get("/api/admin/code-lookup/pdf", params={"code": code}).status_code == 404
    assert read_code(student.get(base + "/result/0").content) == code2
    assert admin.post(base + "/revoke").status_code == 200
    assert admin.get("/api/admin/code-lookup", params={"code": code2}).json()["status"] == 'revoked'
    assert admin.get("/api/admin/code-lookup/pdf", params={"code": code2}).status_code == 200
