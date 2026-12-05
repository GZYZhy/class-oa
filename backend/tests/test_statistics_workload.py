"""办件与考勤的汇总统计

口径要点：
· 只给聚合数字，不列名单（班委看得到数，不带人名走）
· 办理耗时只算已落定的单子（通过 / 驳回），进行中的没有「耗时」
· 出勤率的分子是「到 + 迟到」，请假既不进分子也不进分母

cd backend && python -m pytest tests/test_statistics_workload.py -q
"""
from datetime import datetime, timedelta

import httpx
import pytest

PW = "initpass123"
ADMIN_NO, ADMIN_TAIL = "2024000001", "010001"
STUDENT_NO, STUDENT_TAIL = "2024000002", "010002"


@pytest.fixture
def b(backend):
    inst = backend(db="workload.db", BOOTSTRAP_PASSWORD=PW)
    assert inst.login(password=PW).status_code == 200
    for no, name, tail in (
        (ADMIN_NO, "甲", ADMIN_TAIL),
        (STUDENT_NO, "乙", STUDENT_TAIL),
    ):
        r = inst.client.post("/api/students", json={
            "student_no": no, "name": name, "id_card": f"11010120060101{tail}",
        })
        assert r.status_code == 200, r.text
    assert inst.client.post(
        "/api/setup/finish", json={"admin_student_no": ADMIN_NO},
    ).status_code == 200
    inst.logout()
    assert inst.login(ADMIN_NO, ADMIN_TAIL).status_code == 200
    return inst


def as_student(b):
    c = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    assert c.post(
        "/api/auth/login",
        json={"student_no": STUDENT_NO, "password": STUDENT_TAIL},
    ).status_code == 200
    return c


def test_workload_counts_and_rates(b):
    """一份请假 + 一次点名，汇总里都要出现，且口径对得上"""
    now = datetime.now()
    month = f"{now.year:04d}-{now.month:02d}"

    student = as_student(b)
    r = student.post("/api/leaves", data={
        "leave_type": "事假",
        "reason": "家里有事",
        "start_at": (now - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S"),
        "end_at": (now + timedelta(hours=4)).strftime("%Y-%m-%d %H:%M:%S"),
    })
    assert r.status_code == 200, r.text
    leave_id = r.json()["id"]
    student.close()

    assert b.client.post(f"/api/leaves/{leave_id}/accept").status_code == 200
    assert b.client.post(f"/api/leaves/{leave_id}/approve").status_code == 200

    # 点名：甲报「到」、乙报「无应答」。乙此刻在请假区间内，后端会把「无应答」
    # 改写成「请假」（考勤的请假联动），所以统计里 absent 是 0、leave 是 1
    assert b.client.post("/api/attendance", json={
        "scope": "全班",
        "records": [
            {"student_no": ADMIN_NO, "name": "甲", "status": "present"},
            {"student_no": STUDENT_NO, "name": "乙", "status": "absent"},
        ],
    }).status_code == 200

    data = b.client.get("/api/statistics/workload", params={"months": 6}).json()
    assert data["months"][-1] == month

    leave = next(x for x in data["requests"] if x["key"] == "leave")
    assert leave["total"] == 1
    assert leave["by_status"]["approved"] == 1
    assert leave["monthly"][-1] == {"month": month, "count": 1}
    assert leave["done_count"] == 1 and leave["avg_hours"] is not None

    # 另外两个办件没数据，如实给 0
    for key in ("evpass", "certificate"):
        item = next(x for x in data["requests"] if x["key"] == key)
        assert item["total"] == 0
        assert item["avg_hours"] is None

    today = [row for row in data["attendance"] if row["records"]]
    assert len(today) == 1, data["attendance"]
    row = today[0]
    assert (row["present"], row["absent"], row["leave"]) == (1, 0, 1)
    assert row["expected"] == 2
    # 出勤率只看「到 + 迟到」，请假不进分子也不进分母的分子
    assert row["rate"] == 0.5


def test_workload_needs_committee(b):
    """普通学生没有这块数据（只给班委及以上的汇总）"""
    student = as_student(b)
    r = student.get("/api/statistics/workload")
    assert r.status_code == 403, r.text
    student.close()
