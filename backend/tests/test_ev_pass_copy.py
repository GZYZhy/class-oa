"""电动车行驶证复印件：管理员打印用，按证件实尺略放大贴在 A4 上并带水印

    cd backend && python -m pytest tests/test_ev_pass_copy.py -q
"""

import io

from urllib.parse import unquote

import httpx
from app import pdf_archive
import pytest
from PIL import Image

from app.services.pdf_watermark_service import extract_watermark, parse_watermark_token
from tests.test_scan_api import ADMIN, ADMIN_PW

PW = "initpass123"
MEMBER = "2024000002"


def picture(size, color):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG")
    return buf.getvalue()


def pdf_document():
    doc = pdf_archive.open()
    page = doc.new_page(width=300, height=200)
    page.insert_text((20, 40), "license")
    return doc.tobytes()


@pytest.fixture
def b(backend):
    inst = backend(db="ev-copy.db", BOOTSTRAP_PASSWORD=PW)
    assert inst.login(password=PW).status_code == 200
    for no, name, tail in [(ADMIN, "甲", "010001"), (MEMBER, "乙", "010002")]:
        r = inst.client.post(
            "/api/students",
            json={"student_no": no, "name": name, "id_card": f"11010120050101{tail}"},
        )
        assert r.status_code == 200, r.text
    assert inst.client.post("/api/setup/finish", json={"admin_student_no": ADMIN}).status_code == 200
    inst.logout()
    assert inst.login(ADMIN, ADMIN_PW).status_code == 200
    return inst


def as_member(b):
    c = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    r = c.post("/api/auth/login", json={"student_no": MEMBER, "password": "010002"})
    assert r.status_code == 200, r.text
    return c


def submit(client, files):
    r = client.post(
        "/api/ev-passes",
        data={"brand": "测试车", "plate_number": "京A00001"},
        files=files,
    )
    assert r.status_code == 200, r.text
    return r.json()


def image_rect(page):
    images = page.get_images()
    assert len(images) == 1
    return page.get_image_rects(images[0][0])[0]


def test_copy_pdf_geometry_text_source_and_watermark(b):
    member = as_member(b)
    processed = picture((880, 600), (235, 235, 235))   # 宽图
    original = picture((600, 900), (220, 240, 220))    # 竖图，用来区分取的是哪张
    item = submit(member, [
        ("license_file", ("处理后.jpg", processed, "image/jpeg")),
        ("license_original", ("行驶证.png", original, "image/png")),
    ])
    url = f"/api/ev-passes/{item['id']}/copy-pdf"

    # 非管理员（申请人本人）不能生成复印件
    assert member.get(url).status_code == 403

    r = b.client.get(url)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/pdf")
    assert r.headers["cache-control"] == "no-store"
    assert "行驶证复印件" in unquote(r.headers["content-disposition"])

    doc = pdf_archive.open(stream=r.content, filetype="pdf")
    assert len(doc) == 1
    page = doc[0]
    assert abs(page.rect.width - 595.28) < 1 and abs(page.rect.height - 841.89) < 1  # A4 竖版
    text = page.get_text()
    # 不要标题；姓名学号标在左上角
    assert "电动车行驶证复印件" not in text
    assert "乙" in text and MEMBER in text
    meta = next(block for block in page.get_text("dict")["blocks"]
                if block.get("lines") and "乙" in "".join(
                    span["text"] for line in block["lines"] for span in line["spans"]))
    meta_span = meta["lines"][0]["spans"][0]
    # 左对齐：起点就是左页边距 20mm（56.7pt），不是居中
    assert abs(meta_span["bbox"][0] - 20 * 72 / 25.4) < 2

    # 图片按原比例缩放：宽不超过 100mm、高不超过 70mm，没被拉伸
    rect = image_rect(page)
    w_mm, h_mm = rect.width * 25.4 / 72, rect.height * 25.4 / 72
    assert w_mm <= 100.1 and h_mm <= 70.1
    assert abs((rect.width / rect.height) - (880 / 600)) < 0.02

    # 默认取扫描处理图；选原图时改用原图（竖图，比例对得上）
    r2 = b.client.get(url, params={"source": "original"})
    assert r2.status_code == 200, r2.text
    rect2 = image_rect(pdf_archive.open(stream=r2.content, filetype="pdf")[0])
    assert abs((rect2.width / rect2.height) - (600 / 900)) < 0.02

    # 水印：来源是 evcp、file_id 是这条申请、账号是下这份文件的管理员
    parsed = parse_watermark_token(extract_watermark(r.content))
    assert parsed["source"] == "evcp"
    assert parsed["file_id"] == item["id"]
    assert parsed["user_no"] == ADMIN


def test_copy_pdf_falls_back_and_accepts_pdf_license(b):
    member = as_member(b)

    # 只交原图、没有单独的 .original：选「原图」时回退到 license_file 也能生成
    only = submit(member, [
        ("license_file", ("原图.jpg", picture((800, 600), (200, 200, 250)), "image/jpeg")),
    ])
    r = b.client.get(f"/api/ev-passes/{only['id']}/copy-pdf", params={"source": "original"})
    assert r.status_code == 200, r.text
    assert len(pdf_archive.open(stream=r.content, filetype="pdf")[0].get_images()) == 1

    # 行驶证本身是 PDF 的不提供复印件
    pdf_license = submit(member, [
        ("license_file", ("行驶证.pdf", pdf_document(), "application/pdf")),
    ])
    r = b.client.get(f"/api/ev-passes/{pdf_license['id']}/copy-pdf")
    assert r.status_code == 400
    assert "PDF" in r.json()["detail"]

    # 不存在的申请
    assert b.client.get("/api/ev-passes/999999/copy-pdf").status_code == 404
