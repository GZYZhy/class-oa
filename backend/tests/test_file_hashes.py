"""文件哈希接口：下载字节不变的文件返回 md5 / sha1 / sha256 + size + name

    cd backend && python -m pytest tests/test_file_hashes.py -q

通知附件、资料下载、反馈附件都按原字节下发，哈希要与下载到的内容一致；
资料外链明确不提供哈希接口。
"""

import hashlib

import httpx
import pytest

PW = "initpass123"
ADMIN = "2024000001"
ADMIN_PW = "010001"
STUDENT = "2024000002"
STUDENT_PW = "010002"
OTHER = "2024000003"
OTHER_PW = "010003"


@pytest.fixture
def b(backend):
    inst = backend(db="file_hashes.db", BOOTSTRAP_PASSWORD=PW)
    assert inst.login(password=PW).status_code == 200
    for no, name, tail in (
        (ADMIN, "甲", "010001"),
        (STUDENT, "乙", "010002"),
        (OTHER, "丙", "010003"),
    ):
        r = inst.client.post("/api/students", json={
            "student_no": no, "name": name,
            "id_card": f"11010120050101{tail}",
        })
        assert r.status_code < 300, r.text
    assert inst.client.post(
        "/api/setup/finish", json={"admin_student_no": ADMIN}
    ).status_code == 200
    inst.logout()
    assert inst.login(ADMIN, ADMIN_PW).status_code == 200
    return inst


def _login(b, no, pw):
    b.logout()
    assert b.login(no, pw).status_code == 200


def _expected(blob: bytes, name: str) -> dict:
    return {
        "name": name,
        "size": len(blob),
        "md5": hashlib.md5(blob).hexdigest(),
        "sha1": hashlib.sha1(blob).hexdigest(),
        "sha256": hashlib.sha256(blob).hexdigest(),
    }


def test_notice_attachment_hash_is_public_and_matches_download(b):
    blob = b"notice attachment content\x00\x01"
    r = b.client.post(
        "/api/notices",
        data={"title": "哈希测试通知", "publish_date": "2026-12-30", "content": "正文"},
        files={"attachments": ("说明.txt", blob, "text/plain")},
    )
    assert r.status_code == 200, r.text
    nid = r.json()["id"]

    # 免登录也能取哈希（通知附件本来就是公开的）
    anon = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    h = anon.get(f"/api/notices/{nid}/attachments/0/hash")
    assert h.status_code == 200, h.text
    assert h.json() == _expected(blob, "说明.txt")

    download = anon.get(f"/api/notices/{nid}/attachments/0")
    assert download.status_code == 200
    assert download.content == blob
    assert anon.get(f"/api/notices/{nid}/attachments/9/hash").status_code == 404


def test_resource_hash_requires_login_and_excludes_share_links(b):
    blob = b"%PDF-1.4 resource payload for hash"
    r = b.client.post(
        "/api/admin/resources",
        data={"name": "哈希用资料", "category": "常用表格"},
        files={"file": ("资料.pdf", blob, "application/pdf")},
    )
    assert r.status_code == 200, r.text
    resource_id = r.json()["id"]
    row = next(
        item for item in b.client.get("/api/admin/resources").json()
        if item["id"] == resource_id
    )
    file_name = row["file_name"]

    h = b.client.get(f"/api/resources/file/{file_name}/hash")
    assert h.status_code == 200, h.text
    assert h.json() == _expected(blob, "哈希用资料.pdf")
    before = b.client.get("/api/resources").json()
    assert h.status_code == 200  # 取哈希不算下载，下载次数不动
    assert b.client.get("/api/resources").json() == before
    download = b.client.get(f"/api/resources/file/{file_name}")
    assert download.status_code == 200 and download.content == blob

    # 未登录不能取
    b.logout()
    assert b.client.get(f"/api/resources/file/{file_name}/hash").status_code == 401

    # 外链不加哈希接口：有正常下载，没有 /hash
    assert b.login(ADMIN, ADMIN_PW).status_code == 200
    link = b.client.post(f"/api/resources/{resource_id}/share", json={"days": 7}).json()
    token = link["token"]
    anon = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    assert anon.get(f"/api/resources/share/{token}/file").status_code == 200
    assert anon.get(f"/api/resources/share/{token}/file/hash").status_code == 404


def test_feedback_attachment_hash_keeps_owner_or_committee_rule(b):
    blob = b"feedback file bytes"
    _login(b, STUDENT, STUDENT_PW)
    r = b.client.post(
        "/api/feedback",
        data={"title": "建议", "content": "正文"},
        files={"attachments": ("意见.txt", blob, "text/plain")},
    )
    assert r.status_code == 200, r.text
    fid = r.json()["id"]

    h = b.client.get(f"/api/feedback/{fid}/attachments/0/hash")
    assert h.status_code == 200, h.text
    assert h.json() == _expected(blob, "意见.txt")

    _login(b, OTHER, OTHER_PW)
    assert b.client.get(f"/api/feedback/{fid}/attachments/0/hash").status_code == 404

    _login(b, ADMIN, ADMIN_PW)
    assert b.client.get(f"/api/feedback/{fid}/attachments/0/hash").status_code == 200


def test_watermarked_pdf_is_rejected_by_hash_helper():
    from fastapi import HTTPException

    from app.utils.file_digest import ensure_stable_download

    ensure_stable_download("照片.png", "abc.png")
    with pytest.raises(HTTPException) as exc:
        ensure_stable_download("材料.pdf", "abc.pdf")
    assert exc.value.status_code == 400 and "水印" in exc.value.detail
