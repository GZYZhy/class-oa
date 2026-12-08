"""改学生信息必须真的留下操作日志

    cd backend && python -m pytest tests/test_student_update_log.py -q

盯的是一件事：PUT /api/students/{id} 改完字段之后，operation_logs 里得真有一行。

背景：update_student() 内部自己 commit，日志是之后才 add 进 session 的 ——
1.11.7（f57094e「备注支持 markdown 和附件」）把随后的那个 commit 包进了
「附件变了才提交」的分支，于是「只改字段、不动附件」（日常最多的那种）的
日志写了一行、又随请求结束时 session 关闭被回滚，线上一条也查不到。
"""
import json
from types import SimpleNamespace

import pytest

from conftest import png_bytes

PW = "initpass123"
ADMIN = "2024000001"
ADMIN_PW = "010001"


@pytest.fixture
def sp(backend):
    """初始化完毕、管理员已登录，库里只有他自己这一条学生记录"""
    b = backend(db="student-update-log.db", BOOTSTRAP_PASSWORD=PW)
    assert b.login(password=PW).status_code == 200

    r = b.client.post("/api/students", json={
        "student_no": ADMIN, "name": "甲", "id_card": "110101200501010001",
    })
    assert r.status_code < 300, r.text

    assert b.client.post("/api/setup/finish", json={"admin_student_no": ADMIN}).status_code == 200
    b.logout()
    assert b.login(student_no=ADMIN, password=ADMIN_PW).status_code == 200

    sid = b.rows("SELECT id FROM students WHERE student_no = ?", ADMIN)[0][0]
    return SimpleNamespace(b=b, sid=sid)


def logs(sp):
    """直连库查「修改学生信息」的日志 —— 要断言的就是库里到底有没有这一行"""
    return sp.b.rows(
        "SELECT target, detail FROM operation_logs"
        " WHERE action = '修改学生信息' ORDER BY id"
    )


def put(sp, **fields):
    return sp.b.client.put(f"/api/students/{sp.sid}", data={
        "student_data": json.dumps(fields),
    })


def test_field_change_is_logged(sp):
    """只改一个字段、不碰附件 —— 日志照样得落库"""
    r = put(sp, phone="13800000000")
    assert r.status_code == 200, r.text

    rows = logs(sp)
    assert len(rows) == 1, rows
    assert rows[0][0] == f"{ADMIN} 甲"
    assert "13800000000" in rows[0][1]


def test_saving_without_change_writes_nothing(sp):
    """整张表单原样提交回来不算一次修改，否则日志里全是空动作"""
    assert put(sp, name="甲").status_code == 200
    assert logs(sp) == []


def test_remark_attachment_change_is_logged(sp):
    """只加附件、不动字段时也得记一条（这条路径本来就会提交，一并守上）"""
    r = sp.b.client.put(
        f"/api/students/{sp.sid}",
        data={"student_data": "", "remark_keep_attachments": "[]"},
        files=[("remark_new_attachments", ("证明.png", png_bytes(), "image/png"))],
    )
    assert r.status_code == 200, r.text

    rows = logs(sp)
    assert len(rows) == 1, rows
    assert "备注附件：0 个 → 1 个" in rows[0][1]
