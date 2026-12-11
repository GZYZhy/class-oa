"""我的档案（/students/me）里哪些字段该出现

两条口径：
  - 备注是班委内部记录：本人一律拿不到（哪怕是班委，也不在 /me 里给）
  - 在校状态是本人该知道的：必须返回，不能被当成敏感字段一起裁掉
"""

import httpx
import pytest

PW = "initpass123"
ADMIN = "2024000001"
CM = "2024000002"
STU = "2024000003"
ROSTER = [(ADMIN, "甲", "010001"), (CM, "乙", "010002"), (STU, "丙", "010003")]
TAILS = {no: tail for no, _name, tail in ROSTER}


def as_student(b, no) -> httpx.Client:
    c = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    r = c.post("/api/auth/login", json={"student_no": no, "password": TAILS[no]})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def world(backend):
    b = backend(db="myinfo_profile.db", BOOTSTRAP_PASSWORD=PW)
    assert b.login(password=PW).status_code == 200
    for no, name, tail in ROSTER:
        r = b.client.post("/api/students", json={
            "student_no": no, "name": name, "id_card": f"11010120060101{tail}",
        })
        assert r.status_code < 300, r.text
    assert b.client.post(
        "/api/setup/finish", json={"admin_student_no": ADMIN}
    ).status_code < 300
    return b


def test_me_hides_remark_but_keeps_school_status(world):
    b = world
    for no in (CM, STU):
        b.run("UPDATE students SET remark = ?, school_status = ?, class_position = ? "
              "WHERE student_no = ?",
              "内部评价", "休学", "学习委员", no)
    # 把 CM 提成班委，确认「班委看自己」也不在 /me 里拿到备注
    b.run("UPDATE users SET role = 'committee' WHERE student_no = ?", CM)

    for no in (CM, STU):
        me = as_student(b, no).get("/api/students/me").json()
        assert me["remark"] is None, f"{no} 不该在 /me 里拿到备注"
        assert me["school_status"] == "休学", f"{no} 的在校状态要返回"
        assert me["class_position"] == "学习委员", f"{no} 的班委职务要返回"


def test_committee_can_read_remark_of_others(world):
    """备注没被删掉，只是不在 /me 里给：班委在「学生信息」里照常能查"""
    b = world
    sid = b.rows("SELECT id FROM students WHERE student_no = ?", STU)[0][0]
    b.run("UPDATE students SET remark = ? WHERE student_no = ?", "内部评价", STU)
    b.run("UPDATE users SET role = 'committee' WHERE student_no = ?", CM)

    body = as_student(b, CM).get(f"/api/students/{sid}").json()
    assert body["remark"] == "内部评价"
    # 普通学生连别人的档案都打不开（不是只把备注藏起来）
    cm_sid = b.rows("SELECT id FROM students WHERE student_no = ?", CM)[0][0]
    assert as_student(b, STU).get(f"/api/students/{cm_sid}").status_code == 403
