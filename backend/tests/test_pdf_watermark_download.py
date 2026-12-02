"""PDF 下发口径：系统直接发出去的裸 PDF 一律带隐写水印

    cd backend && python -m pytest tests/test_pdf_watermark_download.py -q

这里只放「横切」的两块：utils/pdf_download 自己的兜底行为，和美备注附件这个口子。
其余功能在各自的测试文件里验水印（certificates / leaves / ev_passes / collections）。
通知附件、资料下载、公开公告、反馈附件按口径不打水印，这里不覆盖。
"""

import pytest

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


def test_watermark_survives_removing_the_page_text():
    """把正文里的水印抹掉，元数据 / XMP / PieceInfo 那几处还能拼回令牌"""
    import pymupdf as fitz

    from app.services import add_invisible_watermark, extract_watermark, make_watermark_token

    token = make_watermark_token(7, "2024000002", source="lea")
    marked = add_invisible_watermark(PDF_REAL, token)

    doc = fitz.open(stream=marked, filetype="pdf")
    for page in doc:
        page.add_redact_annot(page.rect)
        page.apply_redactions()
    stripped = doc.tobytes()
    doc.close()

    assert extract_watermark(stripped) == token, "只抹正文就抹掉了？多通道没生效"
