"""考勤记录的备注

覆盖：写、改、清掉、超长被拒、重复提交不刷日志、权限、列表带上、导出带上。

两处最容易出错的地方：

1. **空串即清掉**。备注只有这一个接口（PATCH 整条替换），没有单独的「删除备注」。
   谁要是给 remark 加上 `min_length=1` 之类的校验，用户就再也没法把写错的备注去掉 ——
   而他只会看到「保存失败」，不知道是自己没填。

2. **没变就不写日志**。备注是高频修改的东西（一句话措辞来回改），每次保存都记一条
   「A → A」的话，操作日志会被淹掉，真正要查的事反而翻不到。

cd backend && python -m pytest tests/test_attendance.py -q
"""
from io import BytesIO

import httpx
import openpyxl
import pytest

PW = "initpass123"

# 2 个学生：甲（管理员，能点名）、乙（普通学生，只配看）
ROSTER = [
    ("2024000001", "甲", "010001"),
    ("2024000002", "乙", "010002"),
]
ADMIN_NO = ROSTER[0][0]


@pytest.fixture
def b(backend):
    """初始化完毕、管理员已登录的后端"""
    inst = backend(db="attendance.db", BOOTSTRAP_PASSWORD=PW)
    assert inst.login(password=PW).status_code == 200

    for no, name, tail in ROSTER:
        r = inst.client.post("/api/students", json={
            "student_no": no, "name": name,
            "id_card": f"11010120060101{tail}",
        })
        assert r.status_code == 200, r.text

    r = inst.client.post("/api/setup/finish", json={"admin_student_no": ADMIN_NO})
    assert r.status_code == 200, r.text

    inst.logout()
    assert inst.login(ADMIN_NO, ROSTER[0][2]).status_code == 200
    return inst


def as_student(b, idx):
    """以第 idx 个学生身份登录的新客户端"""
    no, _, tail = ROSTER[idx]
    c = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    r = c.post("/api/auth/login", json={"student_no": no, "password": tail})
    assert r.status_code == 200, r.text
    return c


def make_record(b, scope="全班", remark=""):
    """上报一次点名，返回记录 id。后面所有备注用例都挂在这条上"""
    r = b.client.post("/api/attendance", json={
        "scope": scope,
        "remark": remark,
        "records": [
            {"student_no": ADMIN_NO, "name": "甲", "status": "present"},
            {"student_no": ROSTER[1][0], "name": "乙", "status": "absent"},
        ],
    })
    assert r.status_code < 300, r.text
    return r.json()["id"]


def remark_logs(b):
    """操作日志里「考勤备注」那几条的 detail"""
    return [r[0] for r in b.rows(
        "SELECT detail FROM operation_logs WHERE action='考勤备注' ORDER BY id"
    )]


def test_create_attendance_accepts_optional_title(b):
    rid = make_record(b, remark="晚自习点名")
    row = b.client.get(f"/api/attendance/{rid}").json()
    assert row["remark"] == "晚自习点名"

    rid = make_record(b, remark="   ")
    row = b.client.get(f"/api/attendance/{rid}").json()
    assert row["remark"] == "", "全空白标题按未填处理"


# ---------- 写 / 改 / 清 ----------

def test_my_attendance_lists_only_records_with_my_row(b):
    """学生端只看到有自己那一行的点名，状态是点名时记下的"""
    make_record(b)
    c = as_student(b, 1)
    r = c.get("/api/attendance/mine")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["total"] == 1
    row = data["items"][0]
    assert (row["type"], row["category"], row["scope"]) == ("attendance", "点名", "全班")
    assert (row["status"], row["status_label"]) == ("absent", "无应答")

    # 管理员自己那条是「到」
    row = b.client.get("/api/attendance/mine").json()["items"][0]
    assert row["status_label"] == "到"

    # 另点一次只有管理员在范围里的名，普通学生不该看到
    r = b.client.post("/api/attendance", json={
        "scope": "共青团员",
        "records": [{"student_no": ADMIN_NO, "name": "甲", "status": "present"}],
    })
    assert r.status_code < 300, r.text
    assert c.get("/api/attendance/mine").json()["total"] == 1
    # 「共青团员」在学生端统一叫「团员」
    scopes = {x["scope"] for x in b.client.get("/api/attendance/mine").json()["items"]}
    assert "团员" in scopes


def test_committee_can_view_another_students_attendance(b):
    """学生详情卡片：班委能看某学生的考勤，普通学生不能借这个接口看别人"""
    make_record(b)
    sid = b.rows("SELECT id FROM students WHERE student_no=?", ROSTER[1][0])[0][0]

    r = b.client.get(f"/api/attendance/student/{sid}")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["total"] == 1
    assert data["items"][0]["status_label"] == "无应答"

    c = as_student(b, 1)
    assert c.get(f"/api/attendance/student/{sid}").status_code == 403
    assert b.client.get("/api/attendance/student/99999").status_code == 404


def test_student_detail_can_list_submitted_cases(b):
    """学生详情卡片：班委能看某学生的办件记录，普通学生不能"""
    from datetime import datetime

    sid = b.rows("SELECT id FROM students WHERE student_no=?", ROSTER[1][0])[0][0]
    b.run(
        "INSERT INTO feedbacks "
        "(student_id, student_no, student_name, title, content, status, created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        sid, ROSTER[1][0], "乙", "宿舍建议", "内容", "unread",
        datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f"),
    )

    r = b.client.get(f"/api/workspace/student/{sid}/submitted")
    assert r.status_code == 200, r.text
    items = r.json()
    assert len(items) == 1
    assert (items[0]["type"], items[0]["title"]) == ("feedback", "宿舍建议")

    c = as_student(b, 1)
    assert c.get(f"/api/workspace/student/{sid}/submitted").status_code == 403
    assert b.client.get("/api/workspace/student/99999/submitted").status_code == 404


def test_writes_and_updates_remark(b):
    """写上、再改成别的，库里和返回值都得跟着变"""
    rid = make_record(b)

    r = b.client.patch(f"/api/attendance/{rid}", json={"remark": "学院临时集合"})
    assert r.status_code == 200, r.text
    assert r.json()["remark"] == "学院临时集合", "PATCH 的返回值要带上新备注"
    assert b.rows("SELECT remark FROM attendance_records WHERE id=?", rid)[0][0] == "学院临时集合"

    r = b.client.patch(f"/api/attendance/{rid}", json={"remark": "学院临时集合，迟到 5 人"})
    assert r.status_code == 200, r.text
    assert b.rows("SELECT remark FROM attendance_records WHERE id=?", rid)[0][0] == "学院临时集合，迟到 5 人"


def test_new_record_starts_with_empty_remark(b):
    """刚点完名的记录没有备注，不是 None —— 前端 `row.remark` 直接当字符串用"""
    rid = make_record(b)
    r = b.client.get(f"/api/attendance/{rid}")
    assert r.status_code == 200, r.text
    assert r.json()["remark"] == ""


def test_empty_remark_clears_it(b):
    """传空串 = 清掉。这是唯一的「删备注」途径，不能被校验挡住"""
    rid = make_record(b)
    b.client.patch(f"/api/attendance/{rid}", json={"remark": "写错了"})

    r = b.client.patch(f"/api/attendance/{rid}", json={"remark": ""})
    assert r.status_code == 200, r.text
    assert r.json()["remark"] == ""
    assert b.rows("SELECT remark FROM attendance_records WHERE id=?", rid)[0][0] == ""


def test_whitespace_only_remark_clears_it(b):
    """只打空格也当清掉：不然存进去一串看不见的空格，页面上显示成「有备注」"""
    rid = make_record(b)
    b.client.patch(f"/api/attendance/{rid}", json={"remark": "先写上"})

    r = b.client.patch(f"/api/attendance/{rid}", json={"remark": "   "})
    assert r.status_code == 200, r.text
    assert b.rows("SELECT remark FROM attendance_records WHERE id=?", rid)[0][0] == ""


def test_surrounding_spaces_are_trimmed(b):
    """首尾空格顺手去掉：从别处复制过来的话很容易带一个"""
    rid = make_record(b)
    r = b.client.patch(f"/api/attendance/{rid}", json={"remark": "  学院集合  "})
    assert r.json()["remark"] == "学院集合"


def test_overlong_remark_is_rejected(b):
    """超过 200 字要被拒，而且不能把已经写好的那条覆盖掉"""
    rid = make_record(b)
    b.client.patch(f"/api/attendance/{rid}", json={"remark": "原有备注"})

    r = b.client.patch(f"/api/attendance/{rid}", json={"remark": "长" * 201})
    assert r.status_code == 422, f"超长备注应当被拒，实际 {r.status_code}"
    assert b.rows("SELECT remark FROM attendance_records WHERE id=?", rid)[0][0] == "原有备注"


# ---------- 日志 ----------

def test_same_remark_writes_no_extra_log(b):
    """没变就不记日志 —— 同一句话保存两遍只该留一条"""
    rid = make_record(b)
    b.client.patch(f"/api/attendance/{rid}", json={"remark": "学院集合"})
    b.client.patch(f"/api/attendance/{rid}", json={"remark": "学院集合"})

    logs = remark_logs(b)
    assert len(logs) == 1, f"重复保存不该多记一条日志：{logs}"


def test_log_keeps_before_and_after(b):
    """日志里要有改动的前后文，否则事后只看到「改过备注」等于没记"""
    rid = make_record(b)
    b.client.patch(f"/api/attendance/{rid}", json={"remark": "学院集合"})
    b.client.patch(f"/api/attendance/{rid}", json={"remark": "学院集合，迟到 5 人"})
    b.client.patch(f"/api/attendance/{rid}", json={"remark": ""})

    logs = remark_logs(b)
    assert len(logs) == 3, logs
    assert "写上" in logs[0] and "学院集合" in logs[0]
    assert "学院集合" in logs[1] and "迟到 5 人" in logs[1], "改的时候要看得见改前是什么"
    assert "清掉" in logs[2], "删备注也要留痕"


def test_remark_log_does_not_claim_a_student(b):
    """备注不属于任何一个学生，不该挂 target_student_nos ——
    挂上去的话，每个人的「被操作记录」里都会凭空多一条和他无关的事
    """
    rid = make_record(b)
    b.client.patch(f"/api/attendance/{rid}", json={"remark": "学院集合"})

    row = b.rows(
        "SELECT target_student_nos FROM operation_logs WHERE action='考勤备注' ORDER BY id DESC LIMIT 1"
    )[0][0]
    assert not row, f"备注日志不该挂具体学生，实际挂了：{row!r}"


# ---------- 权限 ----------

def test_student_cannot_write_remark(b):
    """普通学生改不了（考勤页本来就是班委及以上才看得见）"""
    rid = make_record(b)
    c = as_student(b, 1)
    try:
        r = c.patch(f"/api/attendance/{rid}", json={"remark": "我是学生"})
        assert r.status_code == 403, f"学生不该改得动备注，实际 {r.status_code}"
    finally:
        c.close()
    assert b.rows("SELECT remark FROM attendance_records WHERE id=?", rid)[0][0] == ""


def test_missing_record_is_404(b):
    r = b.client.patch("/api/attendance/999999", json={"remark": "查无此记录"})
    assert r.status_code == 404, r.text


# ---------- 列表与导出 ----------

def test_remark_comes_back_in_list(b):
    """列表接口也要带上：备注就显示在列表那一列上"""
    rid = make_record(b)
    b.client.patch(f"/api/attendance/{rid}", json={"remark": "学院集合"})

    r = b.client.get("/api/attendance", params={"page": 1, "page_size": 20})
    assert r.status_code == 200, r.text
    row = next(x for x in r.json()["items"] if x["id"] == rid)
    assert row["remark"] == "学院集合"


def test_remark_shows_up_in_export(b):
    """导出给人看的那份也得带上 —— 列表里叫标题，导出表头也用同一个名字"""
    rid = make_record(b)
    b.client.patch(f"/api/attendance/{rid}", json={"remark": "学院临时集合"})

    r = b.client.get("/api/attendance/export")
    assert r.status_code == 200, r.text
    ws = openpyxl.load_workbook(BytesIO(r.content)).active
    header = [c.value for c in ws[1]]
    assert "标题" in header, f"导出表头里没有标题列：{header}"
    assert "备注" not in header, f"导出表头还留着旧叫法：{header}"

    col = header.index("标题")
    values = [row[col].value for row in ws.iter_rows(min_row=2)]
    assert set(values) == {"学院临时集合"}, f"明细行上没带标题：{values}"


def test_unwritten_remark_exports_blank(b):
    """没写标题的记录导出时是空的，不能漏出 None 字面量"""
    make_record(b)

    r = b.client.get("/api/attendance/export")
    ws = openpyxl.load_workbook(BytesIO(r.content)).active
    col = [c.value for c in ws[1]].index("标题")
    values = [row[col].value for row in ws.iter_rows(min_row=2)]
    assert all(v is None or v == "" for v in values), f"没写备注的那列应当是空的：{values}"
    assert not any(isinstance(v, str) for v in values), "别把 Python 的 None 当字符串打进单元格"


# ---------- 补点并进同一场 ----------

def test_retry_round_merges_into_same_record(b):
    """「重点无应答」不该新建一场：补点的结果并进原记录，后者覆盖前者

    点名页的「重点无应答」「重点全部」都是同一场里的下一轮。要是每轮都 POST
    一条新记录，列表里一次点名会裂成两三行，应到人数还按行重复累加。
    """
    rid = make_record(b)  # 甲=到，乙=无应答
    total_before = b.rows("SELECT COUNT(*) FROM attendance_records")[0][0]

    # 第二轮只带乙，改成「到」
    r = b.client.post(f"/api/attendance/{rid}/records", json={
        "records": [{"student_no": ROSTER[1][0], "name": "乙", "status": "present"}],
    })
    assert r.status_code == 200, r.text
    assert b.rows("SELECT COUNT(*) FROM attendance_records")[0][0] == total_before, \
        "补点必须是同一场，不能多出一条记录"

    row = b.client.get(f"/api/attendance/{rid}").json()
    statuses = {item["student_no"]: item["status"] for item in row["items"]}
    assert statuses[ROSTER[1][0]] == "present", "后一轮的结果覆盖前一轮"
    assert statuses[ADMIN_NO] == "present", "没提到的学号维持原状态"
    assert row["total"] == 2 and row["present"] == 2, "补点后应到人数不翻倍"
    assert len(row["items"]) == 2, "同一个人不该出现两行明细"

    # 再补一轮：改回无应答，仍不应新增明细
    r = b.client.post(f"/api/attendance/{rid}/records", json={
        "records": [{"student_no": ROSTER[1][0], "name": "乙", "status": "absent"}],
    })
    assert r.status_code == 200, r.text
    row = b.client.get(f"/api/attendance/{rid}").json()
    assert len(row["items"]) == 2 and row["absent"] == 1

    details = [x[0] for x in b.rows(
        "SELECT detail FROM operation_logs WHERE action='点名补点' ORDER BY id"
    )]
    assert len(details) == 2
    assert "到 → 无应答" in details[-1], "日志要写清谁被改成什么"


def test_merge_rejects_unknown_record_and_duplicate_rows(b):
    rid = make_record(b)
    assert b.client.post("/api/attendance/999999/records", json={
        "records": [{"student_no": ADMIN_NO, "name": "甲", "status": "present"}],
    }).status_code == 404

    r = b.client.post(f"/api/attendance/{rid}/records", json={
        "records": [
            {"student_no": ADMIN_NO, "name": "甲", "status": "present"},
            {"student_no": ADMIN_NO, "name": "甲", "status": "absent"},
        ],
    })
    assert r.status_code == 400, "同一学号在一轮里出现两次说明前端算错了"


# ---------- 不涉及 ----------

def test_removed_student_leaves_the_record(b):
    """「不涉及」把此人从本场点名里删掉：不算应到、不算无应答

    点名时某人压根不该被点到（走读生先走了、临时在别处办事），按「不涉及」
    挪出范围。和「无应答」是两回事：无应答留着等人补，不涉及是彻底不关他的事。
    """
    rid = make_record(b)  # 甲=到，乙=无应答
    r = b.client.post(f"/api/attendance/{rid}/records", json={
        "records": [{"student_no": ADMIN_NO, "name": "甲", "status": "present"}],
        "removed": [ROSTER[1][0]],
    })
    assert r.status_code == 200, r.text

    row = b.client.get(f"/api/attendance/{rid}").json()
    assert [i["student_no"] for i in row["items"]] == [ADMIN_NO], "被挪出的人不该留在明细里"
    assert row["total"] == 1, "应到人数要跟着少一人"
    assert row["absent"] == 0, "他不算无应答"

    detail = b.rows(
        "SELECT detail FROM operation_logs WHERE action='点名补点' ORDER BY id DESC LIMIT 1"
    )[0][0]
    assert "不涉及" in detail, "日志要写清他被判成「不涉及」"


def test_removed_only_merge_is_allowed(b):
    """一个人都没点到、只把人挪出去，也是合法的一次合并

    records 原来是必填一项，补点全是「不涉及」时就发不出去 —— 前端只好
    编一条假记录，明细里会凭空多一个人。
    """
    rid = make_record(b)
    r = b.client.post(f"/api/attendance/{rid}/records", json={
        "records": [], "removed": [ROSTER[1][0]],
    })
    assert r.status_code == 200, r.text
    row = b.client.get(f"/api/attendance/{rid}").json()
    assert row["total"] == 1 and row["absent"] == 0


def test_removed_and_reported_cannot_overlap(b):
    """同一学号既上报又移除，说明前端算错了，直接拒"""
    rid = make_record(b)
    r = b.client.post(f"/api/attendance/{rid}/records", json={
        "records": [{"student_no": ADMIN_NO, "name": "甲", "status": "present"}],
        "removed": [ADMIN_NO],
    })
    assert r.status_code == 400
    assert ADMIN_NO in r.json()["detail"]


def test_removing_someone_absent_is_not_an_error(b):
    """移除本来就不在明细里的人：什么都不发生，但也不能报错"""
    rid = make_record(b)  # 甲、乙
    r = b.client.post(f"/api/attendance/{rid}/records", json={
        "records": [{"student_no": ADMIN_NO, "name": "甲", "status": "present"}],
        "removed": ["2024000099"],
    })
    assert r.status_code == 200, r.text
    assert b.client.get(f"/api/attendance/{rid}").json()["total"] == 2


def test_merge_requires_committee_permission(b):
    rid = make_record(b)
    c = as_student(b, 1)
    r = c.post(f"/api/attendance/{rid}/records", json={
        "records": [{"student_no": ROSTER[1][0], "name": "乙", "status": "present"}],
    })
    assert r.status_code == 403


# ---------- 迟到 ----------

def test_late_is_manual_only_and_shows_everywhere(b):
    """「迟到」只能由班委/管理员事后改状态产生，点名上报收不了它

    这条测试同时盯着三个落点：创建接口的闸门、改状态后的计数、学生端和导出
    的中文标签。少一处就会出现「后台看着是迟到，学生看到无应答/导出是 late」。
    """
    # 1) 点名上报不能直接写 late（界面上也没有这个键）
    r = b.client.post("/api/attendance", json={
        "scope": "全班",
        "records": [{"student_no": ADMIN_NO, "name": "甲", "status": "late"}],
    })
    assert r.status_code == 422, f"点名上报不该收迟到，实际 {r.status_code}"

    # 2) 正常点名后，在明细里手动改
    rid = make_record(b)
    r = b.client.patch(f"/api/attendance/{rid}/items/{ADMIN_NO}", json={"status": "late"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert (data["present"], data["late"], data["leave"], data["absent"], data["total"]) == (
        0, 1, 0, 1, 2,
    )

    # 3) 列表与详情一致
    row = next(
        x for x in b.client.get("/api/attendance").json()["items"] if x["id"] == rid
    )
    assert (row["present"], row["late"], row["absent"]) == (0, 1, 1)

    # 4) 学生端标签是「迟到」，不是英文枚举
    mine = b.client.get("/api/attendance/mine").json()["items"]
    assert [x["status_label"] for x in mine] == ["迟到"]

    # 5) 导出状态列也显示中文
    r = b.client.get("/api/attendance/export")
    assert r.status_code == 200, r.text
    ws = openpyxl.load_workbook(BytesIO(r.content)).active
    header = [c.value for c in ws[1]]
    col = header.index("状态")
    values = [row[col].value for row in ws.iter_rows(min_row=2)]
    assert "迟到" in values, f"导出里没有「迟到」：{values}"

    # 6) 操作日志留痕：从「到」改成「迟到」
    detail = b.rows(
        "SELECT detail FROM operation_logs WHERE action='修改考勤' ORDER BY id DESC LIMIT 1"
    )[0][0]
    assert "到 → 迟到" in detail, detail


def test_overview_scope_uses_standard_short_names(b):
    """列表「范围」只出现全班 / 团员 / 班委 / N人，不直接露原始选项"""
    make_record(b, scope="全班")
    ids = {}
    for scope in ("共青团员", "男生", "班委"):
        r = b.client.post("/api/attendance", json={
            "scope": scope,
            "records": [{"student_no": ADMIN_NO, "name": "甲", "status": "present"}],
        })
        assert r.status_code == 200, r.text
        ids[scope] = r.json()["id"]

    items = b.client.get("/api/attendance/overview").json()["items"]
    labels = {i["title"]: i["scope_label"] for i in items if i["type"] == "attendance"}
    assert labels["全班"] == "全班"
    assert labels["共青团员"] == "团员"
    assert labels["班委"] == "班委"
    assert labels["男生"] == "1人"

    # 列表 / 详情 / 导出都用同一套简语
    row = next(
        x for x in b.client.get("/api/attendance").json()["items"]
        if x["id"] == ids["共青团员"]
    )
    assert row["scope_label"] == "团员"
    detail = b.client.get(f"/api/attendance/{ids['共青团员']}").json()
    assert detail["scope_label"] == "团员"

    r = b.client.get("/api/attendance/export")
    ws = openpyxl.load_workbook(BytesIO(r.content)).active
    header = [c.value for c in ws[1]]
    col = header.index("范围")
    values = {row[col].value for row in ws.iter_rows(min_row=2)}
    assert {"全班", "团员", "班委", "1人"} <= values, values

    # 学生端「考勤情况」的参与范围用同一套口径
    mine = b.client.get("/api/attendance/mine").json()["items"]
    scopes = {i["scope"] for i in mine}
    assert "团员" in scopes, scopes
    assert "1人" in scopes, scopes


# ---------- 全勤小工具 ----------

def test_full_attendance_respects_late_and_leave_options(b):
    from datetime import date
    rid = make_record(b)
    day = date.today().isoformat()

    r = b.client.patch(
        f"/api/attendance/{rid}/items/{ROSTER[1][0]}", json={"status": "late"}
    )
    assert r.status_code < 300, r.text

    r = b.client.get("/api/attendance/full-attendance", params={
        "start": day, "end": day, "late_counts": True, "leave_counts": False,
    })
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["total_records"] == 1
    assert [row["student_no"] for row in data["items"]] == [ADMIN_NO, ROSTER[1][0]]
    assert data["items"][1]["late_count"] == 1

    r = b.client.get("/api/attendance/full-attendance", params={
        "start": day, "end": day, "late_counts": False, "leave_counts": False,
    })
    assert [row["student_no"] for row in r.json()["items"]] == [ADMIN_NO]

    assert b.client.patch(
        f"/api/attendance/{rid}/items/{ROSTER[1][0]}", json={"status": "leave"}
    ).status_code < 300
    r = b.client.get("/api/attendance/full-attendance", params={
        "start": day, "end": day, "late_counts": True, "leave_counts": True,
    })
    assert [row["student_no"] for row in r.json()["items"]] == [ADMIN_NO, ROSTER[1][0]]

    c = as_student(b, 1)
    assert c.get("/api/attendance/full-attendance", params={
        "start": day, "end": day,
    }).status_code == 403


def test_leave_holder_is_not_full_attendance_unless_leave_counts(b):
    """没勾「请假算全勤」时，周期内请过假的人一律不算全勤 —— 哪怕一次都没点到

    真会被漏掉的是这一种：每次点名都答「到」，可周期里另有一段已批准请假，
    正好赶在没有安排点名的日子。原来的判法只看明细行里的状态，看不出这回事，
    于是把「请假离开过几天的人」算成了全勤。
    """
    from datetime import date, datetime, timedelta

    rid = make_record(b)  # 甲=到，乙=无应答
    # 乙改成「到」，让「不算全勤」只可能来自那条请假
    assert b.client.patch(
        f"/api/attendance/{rid}/items/{ROSTER[1][0]}", json={"status": "present"}
    ).status_code < 300
    day = date.today()

    def full(**params):
        r = b.client.get("/api/attendance/full-attendance", params={
            "start": day.isoformat(), "end": day.isoformat(), **params,
        })
        assert r.status_code == 200, r.text
        return [row["student_no"] for row in r.json()["items"]]

    # 不加请假时两人都是全勤（作为对照）
    assert full(late_counts=True, leave_counts=False) == [ADMIN_NO, ROSTER[1][0]]

    # 乙在当天有一段已批准请假，但当天并没有为此少点一次名
    b.run(
        "INSERT INTO leave_requests (student_no, student_name, leave_type, "
        "start_at, end_at, status) VALUES (?,?,?,?,?,?)",
        ROSTER[1][0], ROSTER[1][1], "事假",
        datetime.combine(day, datetime.min.time()),
        datetime.combine(day, datetime.min.time()) + timedelta(hours=8),
        "approved",
    )

    assert full(late_counts=True, leave_counts=False) == [ADMIN_NO], \
        "没勾「请假算全勤」，请过假的人就不该在全勤名单里"
    assert full(late_counts=True, leave_counts=True) == [ADMIN_NO, ROSTER[1][0]], \
        "勾了就照旧把他算进来"

    # 未批准的不算：待受理的请假不影响全勤
    b.run("UPDATE leave_requests SET status = 'pending'")
    assert full(late_counts=True, leave_counts=False) == [ADMIN_NO, ROSTER[1][0]]


def test_leave_outside_the_period_does_not_exclude(b):
    """请假与时段没有交集就不该排掉他：判的是重叠，不是「同期有申请」"""
    from datetime import date, datetime, timedelta

    make_record(b)
    day = date.today()
    b.run(
        "INSERT INTO leave_requests (student_no, student_name, leave_type, "
        "start_at, end_at, status) VALUES (?,?,?,?,?,?)",
        ROSTER[1][0], ROSTER[1][1], "事假",
        # 整段都在统计时段之前
        datetime.combine(day - timedelta(days=10), datetime.min.time()),
        datetime.combine(day - timedelta(days=9), datetime.min.time()),
        "approved",
    )

    r = b.client.get("/api/attendance/full-attendance", params={
        "start": day.isoformat(), "end": day.isoformat(),
        "late_counts": True, "leave_counts": False,
    })
    assert r.status_code == 200, r.text
    assert ADMIN_NO in [row["student_no"] for row in r.json()["items"]]


def _attendance_xlsx():
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "考勤"
    ws.append(["学号", "姓名", "序号", "性别", "第一次", "第二次"])
    ws.append([ADMIN_NO, "甲", 1, "男", "到", "迟到"])
    ws.append([ROSTER[1][0], "乙", 2, "女", "无应答", "请假"])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_attendance_excel_import_preview_and_confirm(b):
    student = as_student(b, 1)
    denied = student.post(
        "/api/attendance/import/preview",
        files={"file": ("考勤.xlsx", _attendance_xlsx(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert denied.status_code == 403, denied.text

    r = b.client.post(
        "/api/attendance/import/preview",
        files={"file": ("考勤.xlsx", _attendance_xlsx(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert r.status_code == 200, r.text
    preview = r.json()
    assert [s["title"] for s in preview["sessions"]] == ["第一次", "第二次"]
    assert len(preview["rows"]) == 2
    assert preview["rows"][0]["values"] == {"4": "present", "5": "late"}
    assert preview["rows"][1]["values"] == {"4": "absent", "5": "leave"}

    r = b.client.post("/api/attendance/import/confirm", json={
        "token": preview["token"],
        "sessions": [
            {"key": "4", "occurred_at": "2026-11-01 08:00:00"},
            {"key": "5", "occurred_at": "2026-11-02 09:00:00"},
        ],
    })
    assert r.status_code == 200, r.text
    assert r.json() == {"records_created": 2, "items_created": 4, "skipped_sessions": 0}

    rows = b.rows("SELECT import_batch_id, scope, remark FROM attendance_records ORDER BY id")
    assert len(rows) == 2 and all(row[0] and row[1] == "导入" for row in rows)
    assert [row[2] for row in rows] == ["第一次", "第二次"]
    assert b.rows("SELECT COUNT(*) FROM attendance_import_batches")[0][0] == 1

    overview = b.client.get("/api/attendance/overview", params={
        "start": "2026-11-01", "end": "2026-11-02",
    }).json()["items"]
    assert {row["type"] for row in overview} == {"import"}
    assert {row["title"] for row in overview} == {"第一次", "第二次"}

    full = b.client.get("/api/attendance/full-attendance", params={
        "start": "2026-11-01", "end": "2026-11-02",
        "late_counts": True, "leave_counts": False,
    }).json()
    assert [row["student_no"] for row in full["items"]] == [ADMIN_NO]


def test_attendance_import_status_aliases():
    from openpyxl import Workbook
    from app.services.attendance_import_service import parse_excel

    wb = Workbook()
    ws = wb.active
    headers = ["学号", "到", "迟到", "无应答", "缺勤", "未出勤", "未到", "旷课",
               "请假", "病假", "事假", "公假", "空白", "无", "-", "--", "/",
               "勾1", "勾2", "勾3", "勾4", "勾5", "叉1", "叉2", "叉3", "叉4"]
    ws.append(headers)
    ws.append([ADMIN_NO, "到", "迟到", "无应答", "缺勤", "未出勤", "未到", "旷课",
               "请假", "病假", "事假", "公假", "", "无", "-", "--", "/",
               "✓", "✔", "√", "☑", "✅", "X", "x", "✗", "✘"])
    buf = BytesIO()
    wb.save(buf)
    parsed = parse_excel(buf.getvalue(), "状态.xlsx")
    values = parsed["rows"][0]["values"]
    keys = {session["title"]: session["key"] for session in parsed["sessions"]}
    assert values[keys["到"]] == "present"
    assert values[keys["迟到"]] == "late"
    for title in ("无应答", "缺勤", "未出勤", "未到", "旷课"):
        assert values[keys[title]] == "absent"
    for title in ("请假", "病假", "事假", "公假"):
        assert values[keys[title]] == "leave"
    for title in ("勾1", "勾2", "勾3", "勾4", "勾5"):
        assert values[keys[title]] == "present"
    for title in ("叉1", "叉2", "叉3", "叉4"):
        assert values[keys[title]] == "absent"
    for title in ("空白", "无", "-", "--", "/"):
        assert keys[title] not in values


def test_absent_is_overridden_by_approved_leave(b):
    """已批准请假的人被标成「无应答」时，后端改回「请假」

    前端点名会先查请假、把请假的人直接以 leave 提交；但导入考勤不查、补点会把
    整批人重置成无应答、前端拉请假列表失败时更是整份名单都没有联动。后端兜这一层。

    规则刻意保守：**明确点了「到」的不动** —— 人确实来了（销假返校、提前回来），
    一张请假条不该盖过现场事实。
    """
    from datetime import datetime, timedelta

    now = datetime.now()
    leave = as_student(b, 1)
    r = leave.post("/api/leaves", data={
        "leave_type": "事假",
        "reason": "家里有事",
        "start_at": (now - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S"),
        "end_at": (now + timedelta(hours=6)).strftime("%Y-%m-%d %H:%M:%S"),
    })
    assert r.status_code == 200, r.text
    leave_id = r.json()["id"]
    leave.close()
    assert b.client.post(f"/api/leaves/{leave_id}/accept").status_code == 200
    assert b.client.post(f"/api/leaves/{leave_id}/approve").status_code == 200

    def statuses_of(record_id):
        return dict(b.rows(
            "select student_no, status from attendance_items where record_id = ?",
            record_id,
        ))

    # 点名：两个人都报「无应答」，只有请过假的乙被改成「请假」
    r = b.client.post("/api/attendance", json={
        "scope": "全班",
        "records": [
            {"student_no": ADMIN_NO, "name": "甲", "status": "absent"},
            {"student_no": ROSTER[1][0], "name": "乙", "status": "absent"},
        ],
    })
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert statuses_of(rid) == {ADMIN_NO: "absent", ROSTER[1][0]: "leave"}

    # 补点：把乙重新标成无应答 —— 仍然按请假兜住
    r = b.client.post(f"/api/attendance/{rid}/records", json={
        "records": [
            {"student_no": ROSTER[1][0], "name": "乙", "status": "absent"},
        ],
    })
    assert r.status_code == 200, r.text
    assert statuses_of(rid)[ROSTER[1][0]] == "leave"

    # 明确点了「到」：人确实来了，不覆盖
    r = b.client.post(f"/api/attendance/{rid}/records", json={
        "records": [
            {"student_no": ROSTER[1][0], "name": "乙", "status": "present"},
        ],
    })
    assert r.status_code == 200, r.text
    assert statuses_of(rid)[ROSTER[1][0]] == "present"


def test_import_scope_uses_class_size_when_confirmed(b):
    """预览后新增学生按确认时计数；以后名单变化不改写历史范围。"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(['学号','第一次','第二次'])
    ws.append([ADMIN_NO,'到','到'])
    ws.append([ROSTER[1][0],'到',None])
    stream = BytesIO(); wb.save(stream)
    preview = b.client.post('/api/attendance/import/preview', files={
        'file':('范围.xlsx',stream.getvalue(),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
    }).json()
    # 预览时2人，确认时3人，第一场也只能写2人。
    created=b.client.post('/api/students',json={'student_no':'2024000003','name':'丙','gender':'男'})
    assert created.status_code==200,created.text
    result=b.client.post('/api/attendance/import/confirm',json={
        'token':preview['token'],
        'sessions':[{'key':s['key'],'occurred_at':'2026-12-09 08:00:00'} for s in preview['sessions']],
    })
    assert result.status_code==200,result.text
    records=b.rows('SELECT id,class_size_at_import FROM attendance_records ORDER BY id')
    assert [r[1] for r in records]==[3,3]
    expected={records[0][0]:'2人',records[1][0]:'1人'}
    # 当前名单后来变回2人，第一场仍不能误标全班。
    b.run("DELETE FROM students WHERE student_no='2024000003'")
    for path in ['/api/attendance','/api/attendance/overview']:
        rows=b.client.get(path).json()['items']
        assert {row['id']:row['scope_label'] for row in rows}==expected
    for rid,label in expected.items():
        assert b.client.get(f'/api/attendance/{rid}').json()['scope_label']==label
    mine=b.client.get('/api/attendance/mine').json()['items']
    assert {row['id']:row['scope'] for row in mine}==expected
    exported=b.client.get('/api/attendance/export')
    ws=openpyxl.load_workbook(BytesIO(exported.content)).active
    scope_col=[c.value for c in ws[1]].index('范围')
    assert {row[scope_col] for row in ws.iter_rows(min_row=2,values_only=True)}=={'2人','1人'}
    # 历史记录快照未知，不根据当前2人名单推测为全班。
    b.run('UPDATE attendance_records SET class_size_at_import=NULL')
    assert b.client.get(f'/api/attendance/{records[0][0]}').json()['scope_label']=='2人'


def test_full_import_scope_survives_roster_growth(b):
    preview=b.client.post('/api/attendance/import/preview',files={
        'file':('考勤.xlsx',_attendance_xlsx(),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
    }).json()
    result=b.client.post('/api/attendance/import/confirm',json={
        'token':preview['token'],
        'sessions':[{'key':s['key'],'occurred_at':'2026-12-09 08:00:00'} for s in preview['sessions']],
    })
    assert result.status_code==200,result.text
    assert b.client.post('/api/students',json={'student_no':'2024000003','name':'丙'}).status_code==200
    assert {row['scope_label'] for row in b.client.get('/api/attendance/overview').json()['items']}=={'全班'}
    rid=b.rows('SELECT id FROM attendance_records ORDER BY id')[0][0]
    assert b.client.get(f'/api/attendance/{rid}').json()['scope_label']=='全班'
    # 即便导入人数都是同一性别，也只显示人数，不套用性别/团员范围。
    b.run('DELETE FROM attendance_items WHERE record_id=? AND student_no=?',rid,ROSTER[1][0])
    assert b.client.get(f'/api/attendance/{rid}').json()['scope_label']=='全班'


def test_system_export_can_be_reimported_and_preview_title_edited(b):
    first=make_record(b,remark=' 同名场次 ')
    second=make_record(b,remark=' 同名场次 ')
    # 相同场次名与时刻仍必须保持两场，导出编号负责区分。
    b.run("UPDATE attendance_records SET called_at='2026-12-09 18:23:00',call_date='2026-12-09'")
    exported=b.client.get('/api/attendance/export')
    assert exported.status_code==200
    preview=b.client.post('/api/attendance/import/preview',files={
        'file':('其他实例考勤.xlsx',exported.content,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
    })
    assert preview.status_code==200,preview.text
    data=preview.json()
    assert len(data['sessions'])==2
    assert all(s['title']=='同名场次' for s in data['sessions'])
    assert all(s['occurred_at']=='2026-12-09T18:23:00' for s in data['sessions'])
    assert all(row['values']=={s['key']:('present' if row['student_no']==ADMIN_NO else 'absent') for s in data['sessions']} for row in data['rows'])
    sessions=[{'key':s['key'],'title':'修改后的场次' if i==0 else s['title'],
        'occurred_at':'2026-12-10 19:00:00' if i==0 else s['occurred_at']} for i,s in enumerate(data['sessions'])]
    result=b.client.post('/api/attendance/import/confirm',json={'token':data['token'],'sessions':sessions})
    assert result.status_code==200,result.text
    imported=b.rows('SELECT remark,called_at,scope_label_snapshot FROM attendance_records WHERE import_batch_id IS NOT NULL ORDER BY id')
    assert imported[0][0]=='修改后的场次' and imported[0][1].startswith('2026-12-10 19:00:00')
    assert imported[1][0]=='同名场次' and imported[1][1].startswith('2026-12-09 18:23:00')
    assert all(row[2]=='全班' for row in imported)
