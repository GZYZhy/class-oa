"""个人信息表里「考勤」「办件」两栏：导出接口确实把库里的记录查了出来

    cd backend && python -m pytest tests/test_student_pdf_data.py -q

版式由 tests/test_student_pdf.py 守着（假对象、不起后端）；这里管取数这条线：
学生提交四类办件中的三类（请假、通行证、证明、信息修改），管理员导出他个人的
信息表，PDF 里得逐条对上，状态说的是中文。

全程走接口、不直连库：测试进程的 SessionLocal 指的是仓库 .env 里那个库，
拿来查临时库会连错地方。
"""
import io
import zipfile
from datetime import datetime, timedelta

import httpx
from app import pdf_archive
import pytest

from conftest import png_bytes

PW = "initpass123"
ADMIN = "2024000001"
TARGET = "2024000004"
TAILS = {ADMIN: "010001", TARGET: "010004"}


def as_student(b, no) -> httpx.Client:
    c = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    r = c.post("/api/auth/login", json={"student_no": no, "password": TAILS[no]})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def world(backend):
    """管理员已登录，另有一名学生（TARGET）带着四类办件各一条"""
    b = backend(db="student-pdf-data.db", BOOTSTRAP_PASSWORD=PW)
    assert b.login(password=PW).status_code == 200
    for no, name, tail in ((ADMIN, "甲", "010001"), (TARGET, "丁", "010004")):
        r = b.client.post("/api/students", json={
            "student_no": no, "name": name, "id_card": f"11010120060101{tail}",
        })
        assert r.status_code < 300, r.text
    assert b.client.post(
        "/api/setup/finish", json={"admin_student_no": ADMIN}
    ).status_code == 200
    b.logout()
    assert b.login(student_no=ADMIN, password=TAILS[ADMIN]).status_code == 200

    client = as_student(b, TARGET)
    try:
        start = datetime.now() + timedelta(days=2)
        r = client.post("/api/leaves", data={
            "leave_type": "病假",
            "start_at": start.strftime("%Y-%m-%d %H:%M"),
            "end_at": (start + timedelta(days=2)).strftime("%Y-%m-%d %H:%M"),
            "reason": "发烧需要休息",
        })
        assert r.status_code < 300, r.text

        r = client.post("/api/ev-passes", data={
            "brand": "雅迪", "plate_number": "临 12345",
        }, files={"license_file": ("license.png", png_bytes(), "image/png")})
        assert r.status_code < 300, r.text

        r = client.post("/api/certificates", data={
            "title": "在校证明", "recipient": "示例单位", "confirmed": "true",
        })
        assert r.status_code < 300, r.text

        r = client.post("/api/change-requests", json={
            "qq": "123456789", "email": "ding@example.com",
        })
        assert r.status_code < 300, r.text
    finally:
        client.close()

    return b


def _pdf_text(b, student_no, name, sections=None) -> str:
    """导出一份个人信息表并抽出全文

    *sections* 默认四栏全带 —— 这几条用例验的是取数（库里有没有查对），
    不是勾选逻辑；勾选由 tests/test_exports.py 那几条守着。
    """
    r = b.client.post("/api/export-requests", json={
        "export_type": "pdf_individual",
        "reason": "测试用途",
        "scope_type": "selected",
        "scope_param": {"ids": [b.rows(
            "SELECT id FROM students WHERE student_no = ?", student_no
        )[0][0]]},
        "pdf_sections": ["attendance", "dockets", "grades", "remark"]
        if sections is None else sections,
    })
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "generated", r.json()

    download = b.client.get(f"/api/export-requests/{r.json()['id']}/download")
    assert download.status_code == 200
    with zipfile.ZipFile(io.BytesIO(download.content)) as zf:
        blob = zf.read(f"{student_no}-{name}-个人信息表.pdf")
    return "".join(page.get_text() for page in pdf_archive.open(stream=blob, filetype="pdf"))


def test_all_four_docket_types_reach_the_pdf(world):
    """四类办件一条都不能漏，状态一律是中文"""
    text = _pdf_text(world, TARGET, "丁")

    assert "八、办件记录（共 4 条）" in text
    for kind in ("请假", "电动车通行证", "证明开具", "信息修改"):
        assert kind in text, f"{kind} 这条没印出来"
    # 标题写成人话：车牌、证明名、改了哪两个字段
    assert "雅迪" in text and "临 12345" in text
    assert "在校证明" in text
    assert "QQ" in text and "电子邮箱" in text
    # 状态翻成中文，不许出现英文短码
    assert "待受理" in text
    assert "pending" not in text and "approved" not in text


def test_attendance_section_lists_only_that_student(world):
    """点名里两个人的记录，甲的 PDF 里只有甲那一行"""
    b = world
    r = b.client.post("/api/attendance", json={
        "scope": "全班",
        "remark": "学院临时集合",
        "records": [
            {"student_no": ADMIN, "name": "甲", "status": "present"},
            {"student_no": TARGET, "name": "丁", "status": "absent"},
        ],
    })
    assert r.status_code < 300, r.text

    admin_text = _pdf_text(b, ADMIN, "甲")
    assert "七、考勤记录（共 1 次：到 1）" in admin_text
    assert "学院临时集合" in admin_text

    target_text = _pdf_text(b, TARGET, "丁")
    # 丁在同一场点名里是「无应答」—— 说明按人取，不是把整场抄进去
    assert "七、考勤记录（共 1 次：无应答 1）" in target_text


def _xlsx(headers, rows) -> bytes:
    """现造一份成绩 Excel（表头第 1 行、必须有「学号」列）"""
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_grades_reach_the_pdf_with_rank(world):
    """成绩走同一套导入接口录进去，PDF 里要有分数和位次

    位次只有 grade_service.my_grades 一处实现，导出直接复用它 —— 这条用例就是
    盯着「复用」没断成两份口径。
    """
    b = world
    r = b.client.post(
        "/api/grades/import/preview",
        files={"file": ("成绩.xlsx", _xlsx(
            ["学号", "姓名", "数学", "体育"],
            [[ADMIN, "甲", 100, "通过"], [TARGET, "丁", 60, "通过"]],
        ), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert r.status_code == 200, r.text
    preview = r.json()

    r = b.client.post("/api/grades/import", json={
        "token": preview["token"],
        "name": "期中测验",
        "tested_at": "2026-11-20",
        "subjects": [c["name"] for c in preview["columns"]],
        "subject_modes": {c["name"]: "pass_fail" if c["name"] == "体育" else "score"
                          for c in preview["columns"]},
        "subject_full_scores": {},
        "notify": False,
    })
    assert r.status_code < 300, r.text

    text = _pdf_text(b, TARGET, "丁")
    assert "九、成绩记录（共 1 场）" in text
    assert "期中测验" in text and "2026-11-20" in text
    assert "数学" in text and "60" in text
    assert "体育" in text and "通过" in text
    # 两人考同一科、丁 60 分排在后半段：位次得是 100%（前 100%），
    # 不是空着 —— 说明位次确实按这一科的全部成绩算出来了
    assert "前 100%" in text
