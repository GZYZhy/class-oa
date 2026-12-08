"""学生信息导出：默认字段与管理员自动批准

    cd backend && python -m pytest tests/test_exports.py -q
"""

import io
import zipfile
from datetime import datetime, timedelta

import httpx
import pytest

from conftest import png_bytes

PW = "initpass123"
ADMIN = "2024000001"
CM = "2024000002"
ROSTER = [(ADMIN, "甲", "010001"), (CM, "乙", "010002")]
TAILS = {no: tail for no, _name, tail in ROSTER}


def as_student(b, no) -> httpx.Client:
    c = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    r = c.post("/api/auth/login", json={"student_no": no, "password": TAILS[no]})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def export_backend(backend):
    b = backend(db="exports.db", BOOTSTRAP_PASSWORD=PW)
    assert b.login(password=PW).status_code == 200
    for no, name, tail in ROSTER:
        r = b.client.post("/api/students", json={
            "student_no": no, "name": name, "id_card": f"11010120000101{tail}",
        })
        assert r.status_code < 300, r.text
    assert b.client.post(
        "/api/setup/finish", json={"admin_student_no": ADMIN}
    ).status_code == 200
    b.logout()
    assert b.login(student_no=ADMIN, password=TAILS[ADMIN]).status_code == 200
    return b


def test_default_export_fields_are_name_gender_and_student_no(export_backend):
    r = export_backend.client.get("/api/export-requests/field-groups")
    assert r.status_code == 200, r.text
    assert r.json()["default_fields"] == ["name", "gender", "student_no"]


def test_admin_export_is_auto_approved_and_generated(export_backend):
    b = export_backend
    r = b.client.post("/api/export-requests", json={
        "export_type": "excel_list",
        "scope_type": "all",
        "scope_param": None,
        "fields": ["name", "gender", "student_no"],
    })
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "generated"
    assert data["file_original_name"]
    # 学生身份的管理员 display_name 是空的，早期直接兜底到学号；统一走 account_name 后
    # 应当落学生表里的姓名（「办件记录」的处理人列显示的就是它）
    assert data["reviewer_name"] == "甲", data["reviewer_name"]
    assert data["reviewer_no"] == ADMIN

    mine = b.client.get("/api/export-requests/mine").json()
    assert mine["items"][0]["status"] == "generated"

    detail = b.client.get(f"/api/export-requests/{data['id']}/detail").json()
    assert detail["total"] == 2
    assert [s["student_no"] for s in detail["students"]] == [ADMIN, CM]
    assert [f["label"] for f in detail["fields"]] == ["姓名", "性别", "学号"]
    assert detail["sensitive_fields"] == []
    assert detail["sensitive_notice"] == ""

    download = b.client.get(f"/api/export-requests/{data['id']}/download")
    assert download.status_code == 200
    assert download.content[:2] == b"PK"


def test_committee_export_still_waits_for_admin(export_backend):
    b = export_backend
    assert b.client.put(f"/api/admin/users/{CM}/role", json={"role": "committee"}).status_code == 200
    client = as_student(b, CM)
    try:
        r = client.post("/api/export-requests", json={
            "export_type": "excel_list",
            "scope_type": "all",
            "fields": ["name", "id_card", "family_address"],
        })
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "pending"
        # 详情只对管理员开放：班委连自己提交的那条也读不到被导出人名单
        assert client.get(
            f"/api/export-requests/{r.json()['id']}/detail"
        ).status_code == 403
        detail = b.client.get(f"/api/export-requests/{r.json()['id']}/detail").json()
        labels = [f["label"] for f in detail["sensitive_fields"]]
        assert labels == ["身份证号", "家庭通信地址"]
        assert "无权查看" in detail["sensitive_notice"]

        pdf = client.post("/api/export-requests", json={
            "export_type": "pdf_individual",
            "scope_type": "all",
        })
        assert pdf.status_code == 200, pdf.text
        pdf_detail = b.client.get(
            f"/api/export-requests/{pdf.json()['id']}/detail"
        ).json()
        pdf_labels = [f["label"] for f in pdf_detail["sensitive_fields"]]
        assert "实地照片" in pdf_labels
        assert "身份证号" in pdf_labels

        # 审批人同样要落姓名：班委的办件记录里「处理人」一列读的就是这个字段
        approved = b.client.post(f"/api/export-requests/{r.json()['id']}/approve")
        assert approved.status_code == 200, approved.text
        assert approved.json()["reviewer_name"] == "甲", approved.json()["reviewer_name"]
    finally:
        client.close()


def test_export_download_expires_24_hours_after_approval(export_backend):
    b = export_backend
    r = b.client.post("/api/export-requests", json={
        "export_type": "excel_list",
        "scope_type": "all",
        "fields": ["name"],
    })
    data = r.json()
    old = (datetime.now() - timedelta(hours=25)).strftime("%Y-%m-%d %H:%M:%S")
    b.run("UPDATE export_requests SET reviewed_at = ? WHERE id = ?", old, data["id"])

    mine = b.client.get("/api/export-requests/mine").json()["items"][0]
    assert mine["is_expired"] is True
    assert mine["expires_at"]

    download = b.client.get(f"/api/export-requests/{data['id']}/download")
    assert download.status_code == 410
    assert "24 小时" in download.json()["detail"]


def test_photo_zip_selected_types_skip_missing(export_backend):
    b = export_backend
    PNG = png_bytes()
    admin_sid = b.rows("SELECT id FROM students WHERE student_no = ?", ADMIN)[0][0]
    cm_sid = b.rows("SELECT id FROM students WHERE student_no = ?", CM)[0][0]
    # 甲有高考照、实地照；乙只有高考照；不传证件照
    for sid, types in ((admin_sid, ("gaokao", "on_site")), (cm_sid, ("gaokao",))):
        for type_ in types:
            r = b.client.post(
                f"/api/students/{sid}/photo?type={type_}",
                files={"file": ("photo.png", PNG, "image/png")},
            )
            assert r.status_code < 300, r.text

    r = b.client.post("/api/export-requests", json={
        "export_type": "photo_zip",
        "scope_type": "all",
        "photo_types": ["gaokao_photo", "on_site_photo", "id_photo"],
    })
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "generated", data
    assert data["photo_types"] == ["gaokao_photo", "on_site_photo", "id_photo"]

    download = b.client.get(f"/api/export-requests/{data['id']}/download")
    assert download.status_code == 200
    with zipfile.ZipFile(io.BytesIO(download.content)) as zf:
        names = set(zf.namelist())
    assert "2024000001_甲_高考照片.png" in names
    assert "2024000001_甲_实地照片.png" in names
    assert "2024000002_乙_高考照片.png" in names
    assert not any("证件照" in name for name in names), "缺失照片要自动跳过"


def test_personal_pdf_carries_attendance_and_dockets(export_backend):
    """个人信息表要带这个人的考勤与办件记录 —— 端到端走一遍接口

    版式本身由 tests/test_student_pdf.py 守着（那边不起后端）；这里只验
    「导出接口确实把库里的考勤、办件查出来塞进了 PDF」这条线没断。
    """
    from app import pdf_archive

    b = export_backend
    # 一次点名：甲到、乙请假
    r = b.client.post("/api/attendance", json={
        "scope": "全班",
        "remark": "学院临时集合",
        "records": [
            {"student_no": ADMIN, "name": "甲", "status": "present"},
            {"student_no": CM, "name": "乙", "status": "leave"},
        ],
    })
    assert r.status_code < 300, r.text

    r = b.client.post("/api/export-requests", json={
        "export_type": "pdf_individual",
        "scope_type": "all",
    })
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "generated", r.json()

    download = b.client.get(f"/api/export-requests/{r.json()['id']}/download")
    assert download.status_code == 200
    with zipfile.ZipFile(io.BytesIO(download.content)) as zf:
        blob = zf.read(f"{ADMIN}-甲-个人信息表.pdf")

    pages = pdf_archive.open(stream=blob, filetype="pdf")
    text = "".join(page.get_text() for page in pages)
    assert "七、考勤记录" in text
    assert "学院临时集合" in text, "考勤的标题（点名时填的那句话）要印出来"
    # 每人一份、只含本人的记录：甲只有自己那一行（乙那条请假不该出现在甲的表里）
    assert "共 1 次" in text and "到 1" in text
    assert "请假 1" not in text
    # 办件记录一栏即使没有也要在，写「暂无」
    assert "八、办件记录" in text
    assert "第1页，共" in text
