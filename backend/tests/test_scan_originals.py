"""办件原图：真实接口验证存盘、仅管理员下载、普通下载不变、替换清理与体检引用。"""
import io
import os
import sqlite3
import time
from datetime import datetime, timedelta
from urllib.parse import unquote

import pytest
from PIL import Image
from test_scan_api import _ready, ADMIN, ADMIN_PW


def picture(color, kind):
    buffer = io.BytesIO()
    Image.new("RGB", (24, 32), color).save(buffer, kind)
    return buffer.getvalue()


@pytest.fixture
def materials(backend, tmp_path):
    roots = {kind: tmp_path / kind for kind in ("leave", "evpass", "certificate")}
    def start(**env):
        return backend(**env, LEAVE_DIR=str(roots["leave"]), EV_PASS_DIR=str(roots["evpass"]), CERT_ATTACH_DIR=str(roots["certificate"]))
    return _ready(start, "scan-originals.db"), roots


def request_case(kind):
    if kind == "leave":
        start = (datetime.now() + timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
        return "/api/leaves", {"leave_type": "事假", "start_at": start.isoformat(), "end_at": (start + timedelta(hours=1)).isoformat(), "reason": "测试"}, "proof", "proof_original", "/proof/admin", "/proof"
    if kind == "evpass":
        return "/api/ev-passes", {"brand": "测试车", "plate_number": "测试01"}, "license_file", "license_original", "/license/admin", "/license"
    return "/api/certificates", {"title": "测试证明", "confirmed": "true", "attachment_original_indexes": "0"}, "attachments", "attachment_originals", "/attachment/0/admin", "/attachment/0"


@pytest.mark.parametrize("kind", ["leave", "evpass", "certificate"])
def test_original_storage_permissions_and_cleanup(materials, kind):
    b, roots = materials
    base, form, field, original_field, admin_suffix, own_suffix = request_case(kind)
    processed, original = picture("white", "JPEG"), picture("blue", "PNG")
    response = b.client.post(base, data=form, files=[(field, ("处理后.jpg", processed, "image/jpeg")), (original_field, ("材料.png", original, "image/png"))])
    assert response.status_code == 200, response.text
    item = response.json()
    record = f"{base}/{item['id']}"
    raw_name = item.get("proof_raw_name") or item.get("license_raw_name") or item["attachments"][0]["raw_name"]
    assert raw_name == "材料（原图）.png"
    assert len(list(roots[kind].iterdir())) == 3
    downloaded = b.client.get(record + admin_suffix, params={"original": 1, "download": 1})
    assert downloaded.status_code == 200, downloaded.text
    assert downloaded.content == original
    assert "材料（原图）.png" in unquote(downloaded.headers["content-disposition"])
    # 申请人接口不能靠加 original 参数绕过管理员下载路径。
    assert b.client.get(record + own_suffix, params={"original": 1}).content == processed

    # 即使是旧文件，原图和名称元信息也不能被文件体检误当作孤儿清掉。
    for path in roots[kind].iterdir():
        stamp = time.time() - 7200
        os.utime(path, (stamp, stamp))
    report = b.client.get("/api/admin/data-health").json()
    orphan_files = [entry["file"] for group in report["groups"] if group["key"] == "file_orphan" for entry in group["items"]]
    assert not any(path.name in orphan_files for path in roots[kind].iterdir())

    member = "2024000002"
    assert b.client.post("/api/students", json={"student_no": member, "name": "班委", "id_card": "110101200501010002"}).status_code == 200
    with sqlite3.connect(b.db) as connection:
        connection.execute("UPDATE users SET role='committee' WHERE student_no=?", (member,))
    b.logout()
    assert b.login(student_no=member, password="010002").status_code == 200
    assert b.client.get(record + admin_suffix, params={"original": 1}).status_code == 403
    b.logout()
    assert b.login(student_no=ADMIN, password=ADMIN_PW).status_code == 200

    # 换成普通上传时同时删除旧原图；请求没有新原图时不重复保存。
    form.pop("attachment_original_indexes", None)
    updated = b.client.put(record, data=form, files={field: ("新材料.jpg", processed, "image/jpeg")})
    assert updated.status_code == 200, updated.text
    assert len(list(roots[kind].iterdir())) == 1
    assert b.client.get(record + admin_suffix, params={"original": 1}).status_code == 404
    assert b.client.delete(record).status_code == 200
    assert not list(roots[kind].iterdir())


@pytest.mark.parametrize("kind", ["leave", "evpass", "certificate"])
def test_invalid_original_rolls_back_uploaded_files(materials, kind):
    b, roots = materials
    base, form, field, original_field, _, _ = request_case(kind)
    response = b.client.post(base, data=form, files=[
        (field, ("处理后.jpg", picture("white", "JPEG"), "image/jpeg")),
        (original_field, ("坏图片.png", b"not an image", "image/png")),
    ])
    assert response.status_code == 400
    assert not list(roots[kind].iterdir())
