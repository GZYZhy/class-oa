"""PDF 下发口径：系统直接发出去的裸 PDF 一律带隐写水印

    cd backend && python -m pytest tests/test_pdf_watermark_download.py -q

这里只放「横切」的两块：utils/pdf_download 自己的兜底行为，和美备注附件这个口子。
其余功能在各自的测试文件里验水印（certificates / leaves / ev_passes / collections）。
通知附件、资料下载、公开公告、反馈附件按口径不打水印，这里不覆盖。
"""

import io

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject

from conftest import pdf_bytes, png_bytes

PW = "initpass123"
ADMIN_NO = "2024000001"
STUDENT_NO = "2024000002"
PDF_REAL = pdf_bytes("Sample Remark")


@pytest.fixture
def b(backend):
    """管理员已登录、另有一个普通学生，够验备注附件了"""
    inst = backend(db="pdf-watermark.db", BOOTSTRAP_PASSWORD=PW)
    assert inst.login(password=PW).status_code == 200
    assert inst.client.post("/api/students", json={
        "student_no": ADMIN_NO, "name": "管理员",
        "id_card": "110101200601010001",
    }).status_code == 200
    assert inst.client.post(
        "/api/setup/finish", json={"admin_student_no": ADMIN_NO},
    ).status_code == 200
    inst.logout()
    assert inst.login(ADMIN_NO, "010001").status_code == 200
    assert inst.client.post("/api/students", json={
        "student_no": STUDENT_NO, "name": "张三",
        "id_card": "110101200602020002",
    }).status_code == 200
    return inst


def _sid(b) -> int:
    return b.rows("SELECT id FROM students WHERE student_no = ?", STUDENT_NO)[0][0]


def test_is_pdf_recognises_suffix_and_media_type():
    """后缀和媒体类型认一个就算：学生传上来的东西命名五花八门"""
    from app.utils.pdf_download import is_pdf

    assert is_pdf("证明.PDF")
    assert is_pdf("scan", "application/pdf")
    assert not is_pdf("证明.png", "image/png")
    assert not is_pdf(None, None)


def test_broken_pdf_is_served_as_is_instead_of_failing():
    """打水印失败不能拦着人下载 —— 宁可少一条线索，也不能 500"""
    from app.utils.pdf_download import watermark_pdf_bytes

    stub = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< >>\n%%EOF\n"
    assert watermark_pdf_bytes(stub, "OA-WM:crt:1:2024000001:1700000000000") == stub


def test_the_pdf_remark_attachment_carries_a_watermark(b):
    from app.services import extract_watermark, parse_watermark_token

    sid = _sid(b)
    r = b.client.put(
        f"/api/students/{sid}",
        files={"remark_new_attachments": ("备注.pdf", PDF_REAL, "application/pdf")},
    )
    assert r.status_code == 200, r.text

    pdf = b.client.get(f"/api/students/{sid}/remark-attachments/0").content
    parsed = parse_watermark_token(extract_watermark(pdf))
    assert parsed, "备注附件里没找到水印"
    # 来源码 sra：file_id 是 students.id，和别的表同号也不会串
    assert parsed["source"] == "sra" and parsed["file_id"] == sid
    assert parsed["user_no"] == ADMIN_NO


def test_remark_attachment_preview_and_download_are_logged_apart(b):
    """预览记「查看」、点下载再记一条「下载」—— 前端默认走预览，别一打开就当成下载"""
    sid = _sid(b)
    assert b.client.put(
        f"/api/students/{sid}",
        files={"remark_new_attachments": ("备注.pdf", PDF_REAL, "application/pdf")},
    ).status_code < 300

    rows = lambda: b.rows(
        "SELECT action FROM file_access_logs WHERE source = 'student_remark' ORDER BY id"
    )
    assert [a for (a,) in rows()] == []

    # 预览：inline
    preview = b.client.get(f"/api/students/{sid}/remark-attachments/0")
    assert preview.status_code == 200
    assert preview.headers["content-disposition"].startswith("inline")
    assert [a for (a,) in rows()] == ["view"]

    # 下载：attachment，并且再记一笔 download
    saved = b.client.get(f"/api/students/{sid}/remark-attachments/0?download=true")
    assert saved.status_code == 200
    assert saved.headers["content-disposition"].startswith("attachment")
    assert [a for (a,) in rows()] == ["view", "download"]


def test_a_png_remark_attachment_is_untouched(b):
    """水印只盖 PDF：图片一个字节都不该动（改了就成不了图）"""
    png = png_bytes()
    sid = _sid(b)
    r = b.client.put(
        f"/api/students/{sid}",
        files={"remark_new_attachments": ("备注.png", png, "image/png")},
    )
    assert r.status_code == 200, r.text
    assert b.client.get(f"/api/students/{sid}/remark-attachments/0").content == png


def test_watermark_token_is_signed_and_instance_bound():
    """令牌带实例码 + HMAC 签名：伪造不出来，别的实例签的也认不出

    水印是事后追责用的，**认错比认不出更糟** —— 所以签名不过就不往下查表，
    绝不会拿别的实例的 file_id 去查本库同号记录。
    """
    from app.services import (
        add_invisible_watermark,
        extract_watermark,
        make_watermark_token,
        parse_watermark_token,
        verify_watermark_token,
    )
    from app.services.pdf_watermark_service import _split_token

    token = make_watermark_token(5, "2024000001", source="crt")
    parsed = parse_watermark_token(token)
    assert parsed["source"] == "crt" and parsed["file_id"] == 5
    assert verify_watermark_token(parsed) == ""

    # 改账号（想伪造别人的水印）：签名对不上
    assert "签名" in verify_watermark_token({**parsed, "user_no": "2024000002"})
    # 别的实例签的：实例码对不上，直接认出「不是本实例」
    assert "本实例" in verify_watermark_token({**parsed, "instance": "deadbeef"})

    # 拆段：每一段都读不出前缀，按「OAWM2」全局搜索删除这条路失效
    for seg in _split_token(token):
        assert "OAWM2" not in seg, seg

    # 多通道往返
    marked = add_invisible_watermark(PDF_REAL, token)
    assert extract_watermark(marked) == token


def test_new_watermark_can_be_read_from_each_channel(monkeypatch):
    from app.services import pdf_watermark_service as wm

    monkeypatch.setattr(wm, "_identity_cache", ("1234abcd", b"test-watermark-instance-key"))
    token = wm.make_watermark_token(7, "样本.账号", timestamp=1700000000)
    source = PdfWriter(clone_from=PdfReader(io.BytesIO(PDF_REAL)))
    source.add_metadata({"/Author": "合成样本", "/Keywords": "材料归档"})
    source.xmp_metadata = (
        b'<x:xmpmeta xmlns:x="adobe:ns:meta/">'
        b'<r:RDF xmlns:r="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        b'<r:Description xmlns:dc="http://purl.org/dc/elements/1.1/">'
        b'<dc:identifier>sample-original</dc:identifier>'
        b'</r:Description></r:RDF></x:xmpmeta>'
    )
    source.pages[0].rotate(90)
    marked = PdfReader(io.BytesIO(wm.add_invisible_watermark(_pdf_bytes(source), token)))
    assert marked.metadata.author == "合成样本"
    assert marked.metadata.keywords == "材料归档"
    assert marked.xmp_metadata.dc_identifier == "sample-original"
    assert marked.pages[0].rotation == 90

    page_copy = PdfWriter()
    page_copy.add_page(marked.pages[0])
    xmp_copy = PdfWriter(clone_from=PdfReader(io.BytesIO(PDF_REAL)))
    xmp_copy.xmp_metadata = marked.xmp_metadata
    catalog_copy = PdfWriter(clone_from=PdfReader(io.BytesIO(PDF_REAL)))
    catalog_copy.root_object[NameObject("/OAWM")] = marked.root_object["/OAWM"]

    for single_channel in (page_copy, xmp_copy, catalog_copy):
        assert wm.extract_watermarks(_pdf_bytes(single_channel)) == [token]


def test_new_watermark_keeps_all_candidates_on_repeated_stamps_and_combined_pages(monkeypatch):
    from app.services import pdf_watermark_service as wm

    monkeypatch.setattr(wm, "_identity_cache", ("1234abcd", b"test-watermark-instance-key"))
    first = wm.make_watermark_token(7, "样本1", timestamp=1700000000)
    second = wm.make_watermark_token(8, "样本2", timestamp=1700000000)
    first_pdf = wm.add_invisible_watermark(PDF_REAL, first)
    repeated = wm.add_invisible_watermark(first_pdf, second)
    second_pdf = wm.add_invisible_watermark(PDF_REAL, second)

    # 逐页组合新副本，单页可以独立追溯，重复令牌合并为一个候选。
    combined = PdfWriter()
    for data in (first_pdf, second_pdf, second_pdf):
        combined.add_page(PdfReader(io.BytesIO(data)).pages[0])
    assert wm.extract_watermarks(repeated) == [first, second]
    assert wm.extract_watermarks(_pdf_bytes(combined)) == [first, second]


def _pdf_bytes(writer: PdfWriter) -> bytes:
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()
