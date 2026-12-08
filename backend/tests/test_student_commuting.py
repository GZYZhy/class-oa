"""「是否走读」字段：班委可见、可筛、能导出、跟着 Excel 导入走

    cd backend && python -m pytest tests/test_student_commuting.py -q

这个字段的口径与「是否贫困生」刻意不同：住宿方式不是隐私，班委安排晚间联系、
临时集合都要先知道谁不在校。所以它
  - 在 COMMITTEE_VISIBLE_FIELDS 里（班委看别人时不被置空）；
  - 班委能用它筛选（is_poor 那种 403 不能照搬）；
  - 统计里的分布放顶层，不在 include_sensitive 里。
"""
import io
import zipfile
from types import SimpleNamespace

import httpx
from app import pdf_archive
import pytest

PW = "initpass123"
ADMIN = "2024000001"
CM1 = "2024000002"
CM2 = "2024000003"
TARGET = "2024000004"
STUDENT = "2024000005"
ROSTER = [
    (ADMIN, "甲", "010001"),
    (CM1, "乙", "010002"),
    (CM2, "丙", "010003"),
    (TARGET, "丁", "010004"),
    (STUDENT, "戊", "010005"),
]
TAILS = {no: tail for no, _name, tail in ROSTER}


def as_student(b, no) -> httpx.Client:
    """另开一个客户端以某个学生身份登录"""
    c = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    r = c.post("/api/auth/login", json={"student_no": no, "password": TAILS[no]})
    assert r.status_code == 200, r.text
    return c


def sid_of(b, no) -> int:
    return b.rows("SELECT id FROM students WHERE student_no = ?", no)[0][0]


@pytest.fixture
def world(backend):
    """管理员已登录；两名班委、一个被查看的学生、一个普通学生都在册"""
    b = backend(db="commuting.db", BOOTSTRAP_PASSWORD=PW)
    assert b.login(password=PW).status_code == 200

    for no, name, tail in ROSTER:
        r = b.client.post("/api/students", json={
            "student_no": no, "name": name, "id_card": f"11010120060101{tail}",
        })
        assert r.status_code < 300, r.text

    assert b.client.post(
        "/api/setup/finish", json={"admin_student_no": ADMIN}
    ).status_code == 200
    b.logout()
    assert b.login(student_no=ADMIN, password=TAILS[ADMIN]).status_code == 200

    for no in (CM1, CM2):
        assert b.client.put(
            f"/api/admin/users/{no}/role", json={"role": "committee"}
        ).status_code == 200

    # 丁走读、戊住校，其余保持默认「否」
    for no, value in ((TARGET, "是"), (STUDENT, "否")):
        r = b.client.put(f"/api/students/{sid_of(b, no)}", data={
            "student_data": '{"is_commuting": "%s"}' % value,
        })
        assert r.status_code == 200, r.text

    # 两名班委各开一个客户端（会话是按 client 存的）
    cm1 = as_student(b, CM1)
    cm2 = as_student(b, CM2)
    yield SimpleNamespace(b=b, cm1=cm1, cm2=cm2)
    cm1.close()
    cm2.close()


# ---------- 班委可见 ----------

def test_committee_sees_commuting_but_not_poverty(world):
    """走读对班委可见，贫困生仍然隐藏 —— 两个字段的口径不一样"""
    body = world.cm1.get(f"/api/students/{sid_of(world.b, TARGET)}").json()
    assert body["sensitive_hidden"] is True
    assert body["is_commuting"] == "是", "走读是班委可见字段，不该被置空"
    assert body["is_poor"] is None, "贫困生仍然只给管理员"


def test_committee_can_filter_by_commuting(world):
    """班委能按走读筛；贫困生筛选仍然 403"""
    r = world.cm1.get("/api/students", params={"is_commuting": "是", "page_size": 100})
    assert r.status_code == 200, r.text
    assert [i["student_no"] for i in r.json()["items"]] == [TARGET]

    r = world.cm1.get("/api/students", params={"is_commuting": "否", "page_size": 100})
    assert r.status_code == 200, r.text
    assert {i["student_no"] for i in r.json()["items"]} == {ADMIN, CM1, CM2, STUDENT}

    assert world.cm1.get(
        "/api/students", params={"is_poor": "是"}
    ).status_code == 403


def test_commuting_is_not_a_keyword_search_column(world):
    """走读**不进**关键词搜索：存的是「是/否」，搜「是」会把全班带出来

    要按走读找人就用 is_commuting 筛选参数 —— 那才是这个字段的正经用法。
    """
    r = world.cm1.get("/api/students", params={"keyword": "走读", "page_size": 100})
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 0, "库里存的是「是/否」，没有「走读」两个字"


def test_statistics_commuting_is_not_sensitive(world):
    """走读分布班委就该拿得到（和在校状态同等待遇）"""
    cm = world.cm1.get("/api/students/statistics")
    assert cm.status_code == 200, cm.text
    assert cm.json()["commuting"]["是"] == 1
    assert cm.json()["commuting"]["否"] == 4
    # 贫困生那种仍然只在管理员那份里
    assert "poor_student" not in cm.json()
    assert world.b.client.get("/api/students/statistics").json()["poor_student"] is not None


def test_student_sees_own_commuting(world):
    """本人看自己的档案时不受限，走读照常返回"""
    client = as_student(world.b, TARGET)
    try:
        assert client.get("/api/students/me").json()["is_commuting"] == "是"
    finally:
        client.close()


# ---------- 导出 ----------

def test_excel_export_has_the_commuting_column(world):
    """Excel 勾了「是否走读」就该有这一列、值也对"""
    b = world.b
    r = b.client.post("/api/export-requests", json={
        "export_type": "excel_list",
        "reason": "测试用途",
        "scope_type": "all",
        "fields": ["student_no", "name", "is_commuting"],
    })
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "generated", r.json()

    download = b.client.get(f"/api/export-requests/{r.json()['id']}/download")
    assert download.status_code == 200

    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(download.content))
    ws = wb.active
    headers = [c.value for c in ws[1]]
    assert headers == ["学号", "姓名", "是否走读"], headers
    rows = {row[0]: row[2] for row in ws.iter_rows(min_row=2, values_only=True)}
    assert rows[TARGET] == "是"
    assert rows[STUDENT] == "否"


def test_personal_pdf_shows_commuting(world):
    """个人信息表的「宿舍与职务」栏里要有是否走读"""
    b = world.b
    r = b.client.post("/api/export-requests", json={
        "export_type": "pdf_individual",
        "reason": "测试用途",
        "scope_type": "selected",
        "scope_param": {"ids": [sid_of(b, TARGET)]},
    })
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "generated", r.json()

    download = b.client.get(f"/api/export-requests/{r.json()['id']}/download")
    with zipfile.ZipFile(io.BytesIO(download.content)) as zf:
        blob = zf.read(f"{TARGET}-丁-个人信息表.pdf")

    text = "".join(page.get_text() for page in pdf_archive.open(stream=blob, filetype="pdf"))
    assert "是否走读" in text
    assert "是" in text


def test_export_by_filter_accepts_commuting(world):
    """按当前筛选导出时，走读条件要跟着走（否则会导出一份「全部」）"""
    b = world.b
    r = b.client.post("/api/export-requests", json={
        "export_type": "excel_list",
        "reason": "测试用途",
        "scope_type": "filtered",
        "scope_param": {"is_commuting": "是"},
        "fields": ["student_no", "name"],
    })
    assert r.status_code == 200, r.text

    detail = b.client.get(f"/api/export-requests/{r.json()['id']}/detail").json()
    assert [s["student_no"] for s in detail["students"]] == [TARGET]


# ---------- 导入 ----------

def _xlsx(headers, rows) -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _import(b, headers, rows):
    r = b.client.post(
        "/api/students/import/preview",
        files={"file": ("名单.xlsx", _xlsx(headers, rows),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert r.status_code == 200, r.text
    preview = r.json()
    r = b.client.post("/api/students/import", json={"token": preview["token"]})
    assert r.status_code == 200, r.text
    return r.json()


def test_import_reads_the_commuting_column(world):
    """表里带「走读」列就照它写"""
    b = world.b
    result = _import(
        b,
        ["学号", "姓名", "走读"],
        [[STUDENT, "戊", "是"], [CM2, "丙", "否"]],
    )
    assert result["updated"] == 2, result
    rows = dict(b.rows("SELECT student_no, is_commuting FROM students"))
    assert rows[STUDENT] == "是"
    assert rows[CM2] == "否"


def test_import_without_the_column_keeps_existing_value(world):
    """表里没有走读列时**不许覆盖**已有值 —— 老 Excel 都没这列

    导入是覆盖语义：缺列时若往里塞个默认「否」，走读的人会全被改成住校。
    """
    b = world.b
    assert dict(b.rows("SELECT student_no, is_commuting FROM students"))[TARGET] == "是"

    result = _import(b, ["学号", "姓名"], [[TARGET, "丁"], [STUDENT, "戊"]])
    assert result["updated"] == 2, result
    assert dict(b.rows("SELECT student_no, is_commuting FROM students"))[TARGET] == "是"


def test_import_accepts_both_header_names(world):
    """「是否走读」和「走读」两种表头都认"""
    b = world.b
    _import(b, ["学号", "姓名", "是否走读"], [[STUDENT, "戊", "是"]])
    assert dict(b.rows("SELECT student_no, is_commuting FROM students"))[STUDENT] == "是"
