"""班委学生详情成绩汇总：口径、权限、分页、搜索和实时修改。"""

import sqlite3
from tests.test_grades import ROSTER, as_student
from tests.test_grades import g as g


def test_student_grade_history(g):
    b = g.b
    ids = {no: sid for sid, no in b.rows("SELECT id,student_no FROM students")}
    def endpoint(no):
        return f"/api/grades/student/{ids[no]}"
    r = b.client.get(endpoint(ROSTER[1][0]), params={"page_size": 1})
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["total"] == 2 and result["page"] == 1
    assert len(result["items"]) == 1 and result["items"][0]["test_id"] == g.t2
    math = result["items"][0]["scores"][0]
    assert math["value"] == "100" and math["rank_percent"] == 25
    assert (
        math["full_score"] == 100
        and math["passed"] is True
        and math["result"] == "及格"
    )
    page2 = b.client.get(
        endpoint(ROSTER[1][0]), params={"page_size": 1, "page": 2}
    ).json()
    assert page2["items"][0]["test_id"] == g.t1
    scores = {s["subject"]: s for s in page2["items"][0]["scores"]}
    assert scores["数学"]["full_score"] == 150 and scores["数学"]["rank_percent"] == 50
    assert (
        scores["体育"]["full_score"] is None and scores["体育"]["rank_percent"] is None
    )
    assert scores["体育"]["passed"] is True and scores["体育"]["result"] == "通过"
    assert (
        b.client.get(endpoint(ROSTER[1][0]), params={"page": 999}).json()["items"] == []
    )
    assert (
        b.client.get(endpoint(ROSTER[1][0]), params={"keyword": "高数"}).json()["total"]
        == 1
    )
    assert (
        b.client.get(endpoint(ROSTER[1][0]), params={"keyword": "不存在"}).json()[
            "total"
        ]
        == 0
    )
    assert (
        b.client.get(endpoint(ROSTER[1][0]), params={"keyword": "%"}).json()["total"]
        == 0
    )
    # 0 分不当成空，缺考不参与排名，通过制有独立结果。
    zero = b.client.get(endpoint(ROSTER[3][0]), params={"keyword": "高数"}).json()[
        "items"
    ][0]["scores"][0]
    assert (
        zero["value"] == "0" and zero["rank_percent"] == 100 and zero["passed"] is False
    )
    absent = b.client.get(endpoint(ROSTER[4][0])).json()["items"][0]["scores"][0]
    assert (
        absent["result"] == "缺考"
        and absent["passed"] is None
        and absent["rank_percent"] is None
    )
    assert b.client.get(endpoint(ROSTER[6][0])).json()["total"] == 0
    # 新科目没有成绩也要显示；增删改立即反映，不另存汇总。
    subject = b.client.post(
        f"/api/grades/{g.t1}/subjects",
        json={"name": "新增科目", "mode": "score", "full_score": 200},
    )
    assert subject.status_code == 200, subject.text
    scores = b.client.get(endpoint(ROSTER[1][0]), params={"keyword": "高数"}).json()[
        "items"
    ][0]["scores"]
    empty = next(s for s in scores if s["subject"] == "新增科目")
    assert (
        empty["value"] == "" and empty["result"] == "未录入" and empty["passed"] is None
    )
    assert empty["full_score"] == 200 and empty["rank_percent"] is None
    for mark in ["免修", "缓考", "违纪"]:
        with sqlite3.connect(b.db) as con:
            con.execute(
                "UPDATE grade_items SET mark=? WHERE student_no=? AND test_id=?",
                (mark, ROSTER[4][0], g.t1),
            )
        assert (
            b.client.get(endpoint(ROSTER[4][0])).json()["items"][0]["scores"][0][
                "result"
            ]
            == mark
        )
    # 权限及本人接口响应保持原样，不返回全班成绩。
    assert b.client.get("/api/grades/student/999999").status_code == 404
    assert (
        b.client.get(endpoint(ROSTER[1][0]), params={"page_size": 101}).status_code
        == 422
    )
    student = as_student(b, 1)
    assert student.get(endpoint(ROSTER[0][0])).status_code == 403
    own = student.get("/api/grades/mine").json()
    assert set(own[0]["scores"][0]) == {"subject", "value", "mode", "rank_percent"}
    student.close()
    with sqlite3.connect(b.db) as con:
        con.execute(
            "UPDATE users SET role='committee' WHERE student_no=?", (ROSTER[1][0],)
        )
    committee = as_student(b, 1)
    assert committee.get(endpoint(ROSTER[0][0])).status_code == 200
    committee.close()
    assert b.client.delete(f"/api/grades/{g.t2}").status_code == 200
    assert b.client.get(endpoint(ROSTER[1][0])).json()["total"] == 1
    b.logout()
    assert b.client.get(endpoint(ROSTER[1][0])).status_code == 401
