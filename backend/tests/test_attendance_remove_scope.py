"""把某人从考勤 / 签到范围里事后移出，并降级范围标记

    cd backend && python -m pytest tests/test_attendance_remove_scope.py -q

覆盖点：
- 点名：删除明细行、范围标记从「全班 / 团员 / 班委 / N人」降级为剩余人数；
  最后一位不能删除；签到生成的考勤不能在点名侧移出。
- 签到：未结束、宽限期、迟到期、已签到、未签到、已结算 各种状态下移出都正确；
  移出后本人不能再签；已结算的同步删考勤明细并更新范围标记；最后一位不能删除。
"""
from datetime import datetime, timedelta

import pytest

from tests.test_checkins import (
    ADMIN,
    PEOPLE,
    _as_admin,
    _create,
    _login,
    _sign,
    _upload_photo,
    _world,
)


@pytest.fixture
def cb(backend):
    return _world(backend, "remove_scope.db")


def _rollcall(b, scope, records, remark="范围测试"):
    r = b.client.post("/api/attendance", json={
        "scope": scope, "remark": remark,
        "records": [{"student_no": no, "name": name, "status": status}
                    for no, name, status in records],
    })
    assert r.status_code == 200, r.text
    return r.json()


# ---------- 点名记录 ----------

def test_rollcall_remove_downgrades_scope_and_hides_for_student(cb):
    """点名明细移出：删行、范围「全班」→「N人」，本人考勤里也不再有这一条"""
    record = _rollcall(cb, "全班", [
        (ADMIN, "甲", "present"),
        (PEOPLE[0][0], "学生02", "absent"),
        (PEOPLE[1][0], "学生03", "present"),
    ])
    assert record["scope_label"] == "全班"

    r = cb.client.delete(f"/api/attendance/{record['id']}/items/{PEOPLE[0][0]}")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["scope_label"] == "2人", "范围标记降级成剩余人数"
    assert data["total"] == 2
    assert data["absent"] == 0
    assert [i["student_no"] for i in data["items"]] == sorted([ADMIN, PEOPLE[1][0]])

    # 列表里那一行也跟着变
    row = next(x for x in cb.client.get("/api/attendance").json()["items"] if x["id"] == record["id"])
    assert row["scope_label"] == "2人"
    assert row["total"] == 2

    # 被移出的人自己的考勤记录里不再有这一条
    _login(cb, PEOPLE[0][0])
    mine = cb.client.get("/api/attendance/mine").json()["items"]
    assert not any(it["type"] == "attendance" and it["title"] == "范围测试" for it in mine)
    _as_admin(cb)

    # 操作日志留痕
    logs = cb.rows("SELECT detail FROM operation_logs WHERE action='移出考勤范围'")
    assert logs and PEOPLE[0][0] in logs[-1][0] and "2人" in logs[-1][0]


def test_rollcall_remove_from_n_people_becomes_n_minus_one(cb):
    """已经是「N人」的范围，移出一人后变成「N-1人」"""
    record = _rollcall(cb, "男生", [
        (ADMIN, "甲", "present"),
        (PEOPLE[0][0], "学生02", "present"),
        (PEOPLE[1][0], "学生03", "absent"),
    ])
    r = cb.client.delete(f"/api/attendance/{record['id']}/items/{PEOPLE[1][0]}")
    assert r.status_code == 200, r.text
    assert r.json()["scope_label"] == "2人"
    r = cb.client.delete(f"/api/attendance/{record['id']}/items/{PEOPLE[0][0]}")
    assert r.json()["scope_label"] == "1人"


def test_rollcall_last_person_cannot_be_removed(cb):
    record = _rollcall(cb, "全班", [(ADMIN, "甲", "present")])
    r = cb.client.delete(f"/api/attendance/{record['id']}/items/{ADMIN}")
    assert r.status_code == 400
    assert "最后一位" in r.json()["detail"]
    assert cb.client.get(f"/api/attendance/{record['id']}").json()["total"] == 1


def test_rollcall_remove_unknown_or_other_scope_rejected(cb):
    record = _rollcall(cb, "全班", [(ADMIN, "甲", "present"), (PEOPLE[0][0], "学生02", "present")])
    assert cb.client.delete(f"/api/attendance/{record['id']}/items/{PEOPLE[4][0]}").status_code == 404


def test_checkin_generated_attendance_cannot_be_removed_from_rollcall_side(cb):
    event = _create(cb, [PEOPLE[0][0], PEOPLE[1][0]])
    detail = cb.client.post(f"/api/checkins/{event['id']}/close").json()
    rid = detail["attendance_record_id"]
    r = cb.client.delete(f"/api/attendance/{rid}/items/{PEOPLE[0][0]}")
    assert r.status_code == 400
    assert "签到" in r.json()["detail"]


# ---------- 签到：未结束 / 已签到 / 未签到 ----------

def test_checkin_ongoing_remove_unsigned_and_signed(cb):
    """进行中：未签的删掉后不能再签；已签的连同签到记录与照片一并删除"""
    event = _create(cb, [no for no, _ in PEOPLE[:3]], require_photo=True)
    code = event["code"]
    assert event["scope_label"] == "3人"

    # 学生02 签到并传照片
    _login(cb, PEOPLE[0][0])
    token = _upload_photo(cb, code)
    assert _sign(cb, code, photo_token=token).status_code == 200
    _as_admin(cb)

    # 移出未签到的学生04
    r = cb.client.delete(f"/api/checkins/{event['id']}/targets/{PEOPLE[2][0]}")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["scope_label"] == "2人"
    assert data["target_count"] == 2
    assert {t["student_no"] for t in data["targets"]} == {PEOPLE[0][0], PEOPLE[1][0]}

    # 移出已签到的学生02：目标与照片都没了
    photo_rows = cb.rows(
        "SELECT photo_file FROM checkin_targets WHERE checkin_id=? AND student_no=?",
        event["id"], PEOPLE[0][0],
    )
    assert photo_rows and photo_rows[0][0]
    r = cb.client.delete(f"/api/checkins/{event['id']}/targets/{PEOPLE[0][0]}")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["signed_count"] == 0
    assert data["target_count"] == 1
    assert data["scope_label"] == "1人"
    assert not cb.rows(
        "SELECT 1 FROM checkin_targets WHERE checkin_id=? AND student_no=?",
        event["id"], PEOPLE[0][0],
    )

    # 被移出的人打开链接：不再是目标，也不能签
    _login(cb, PEOPLE[2][0])
    public = cb.client.get(f"/api/checkins/public/{code}").json()
    assert public["is_target"] is False and public["can_sign"] is False
    assert _sign(cb, code).status_code in (400, 403)
    # 已签但被移出的人同样不能再签
    _login(cb, PEOPLE[0][0])
    assert cb.client.get(f"/api/checkins/public/{code}").json()["is_target"] is False


def test_checkin_remove_last_person_rejected(cb):
    event = _create(cb, [PEOPLE[0][0]])
    r = cb.client.delete(f"/api/checkins/{event['id']}/targets/{PEOPLE[0][0]}")
    assert r.status_code == 400
    assert "最后一位" in r.json()["detail"]
    detail = cb.client.get(f"/api/checkins/{event['id']}").json()
    assert detail["target_count"] == 1 and detail["scope_label"] == "1人"


# ---------- 签到：宽限期 / 迟到期 ----------

def _move_deadline(b, checkin_id, past_minutes):
    end_at = datetime.now() - timedelta(minutes=past_minutes)
    b.run("UPDATE checkins SET end_at=? WHERE id=?", end_at.isoformat(" "), checkin_id)


def test_checkin_grace_period_remove_then_settles_without_removed(cb):
    """在宽限期（未结束）移出：仍能操作，之后结算不再包含此人"""
    event = _create(cb, [no for no, _ in PEOPLE[:3]], grace_minutes=5)
    # 截止过 2 分钟 → 仍在宽限期，进行中
    _move_deadline(cb, event["id"], 2)
    assert cb.client.get(f"/api/checkins/{event['id']}").json()["status"] == "ongoing"

    r = cb.client.delete(f"/api/checkins/{event['id']}/targets/{PEOPLE[2][0]}")
    assert r.status_code == 200, r.text
    assert r.json()["scope_label"] == "2人"

    # 过了宽限与迟到期后自动结算，只含剩下两人
    _move_deadline(cb, event["id"], 7)
    data = cb.client.get(f"/api/checkins/{event['id']}").json()
    assert data["status"] == "ended" and data["finalized_at"]
    targets = {t["student_no"] for t in data["targets"]}
    assert targets == {PEOPLE[0][0], PEOPLE[1][0]}
    record = cb.client.get(f"/api/attendance/{data['attendance_record_id']}").json()
    assert record["total"] == 2
    assert record["scope_label"] == "2人"
    assert {i["student_no"] for i in record["items"]} == targets


def test_checkin_late_period_remove_allowed_and_keeps_others_late(cb):
    """在迟到期（已过宽限、未结束）移出未签的人，其余已签的迟到状态不受影响"""
    event = _create(
        cb, [no for no, _ in PEOPLE[:3]],
        grace_minutes=5, late_minutes=5,
    )
    # 学生02 在迟到期签到（记为迟到）
    _move_deadline(cb, event["id"], 7)
    _login(cb, PEOPLE[0][0])
    # 直接以当前时刻（迟到期内）签到：fixed 模式没有开页凭证时 arrival_status 会判 late
    assert _sign(cb, event["code"]).status_code == 200
    _as_admin(cb)

    detail = cb.client.get(f"/api/checkins/{event['id']}").json()
    assert detail["status"] == "ongoing"
    by_no = {t["student_no"]: t for t in detail["targets"]}
    assert by_no[PEOPLE[0][0]]["signed_at"] is not None
    assert by_no[PEOPLE[0][0]]["status"] == "late"

    r = cb.client.delete(f"/api/checkins/{event['id']}/targets/{PEOPLE[1][0]}")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["scope_label"] == "2人"
    assert data["target_count"] == 2

    # 迟到期结束后结算：只有未移出的人
    _move_deadline(cb, event["id"], 11)
    done = cb.client.get(f"/api/checkins/{event['id']}").json()
    assert done["status"] == "ended"
    statuses = {t["student_no"]: t["status"] for t in done["targets"]}
    assert statuses == {PEOPLE[0][0]: "late", PEOPLE[2][0]: "absent"}


# ---------- 签到：已结算 ----------

def test_checkin_settled_remove_updates_attendance_and_scope(cb):
    event = _create(cb, [no for no, _ in PEOPLE[:4]])
    close = cb.client.post(f"/api/checkins/{event['id']}/close").json()
    rid = close["attendance_record_id"]
    before = cb.client.get(f"/api/attendance/{rid}").json()
    assert before["scope_label"] == "4人"
    assert before["total"] == 4

    r = cb.client.delete(f"/api/checkins/{event['id']}/targets/{PEOPLE[3][0]}")
    assert r.status_code == 200, r.text
    detail = r.json()
    assert detail["target_count"] == 3
    assert detail["scope_label"] == "3人"

    after = cb.client.get(f"/api/attendance/{rid}").json()
    assert after["total"] == 3
    assert after["scope_label"] == "3人"
    assert all(i["student_no"] != PEOPLE[3][0] for i in after["items"])

    # 考勤列表 / 汇总里签到那一行也同步成 3 人
    overview = cb.client.get("/api/attendance/overview").json()["items"]
    row = next(x for x in overview if x["type"] == "checkin" and x["id"] == event["id"])
    assert row["scope_label"] == "3人" and row["total"] == 3

    # 被移出的人「我的考勤」也不再出现这一条
    _login(cb, PEOPLE[3][0])
    mine = cb.client.get("/api/attendance/mine").json()["items"]
    assert not any(it["type"] == "checkin" and it["id"] == event["id"] for it in mine)
    _as_admin(cb)


def test_checkin_remove_requires_sign_target_and_permission(cb):
    event = _create(cb, [PEOPLE[0][0], PEOPLE[1][0]])
    # 不在范围里的人 404
    assert cb.client.delete(f"/api/checkins/{event['id']}/targets/{PEOPLE[4][0]}").status_code == 404
    # 普通学生不能移出
    _login(cb, PEOPLE[0][0])
    assert cb.client.delete(f"/api/checkins/{event['id']}/targets/{PEOPLE[1][0]}").status_code == 403
    _as_admin(cb)


# ---------- 范围标记：团员 / 班委 也降级成人数 ----------

def test_league_and_committee_scope_downgrade_to_count(cb):
    # 把学生02、03 设为团员，以「团员」范围发布签到
    for no, _ in PEOPLE[:2]:
        cb.run("UPDATE students SET political_status='共青团员' WHERE student_no=?", no)
    event = _create(cb, [no for no, _ in PEOPLE[:2]])
    assert event["scope_label"] == "团员"
    r = cb.client.delete(f"/api/checkins/{event['id']}/targets/{PEOPLE[1][0]}")
    assert r.status_code == 200, r.text
    assert r.json()["scope_label"] == "1人"

    # 班委范围同理
    cb.run("UPDATE users SET role='committee' WHERE student_no=?", PEOPLE[2][0])
    cb.run("UPDATE users SET role='committee' WHERE student_no=?", ADMIN)
    committee = _create(cb, [ADMIN, PEOPLE[2][0]])
    assert committee["scope_label"] == "班委"
    r = cb.client.delete(f"/api/checkins/{committee['id']}/targets/{PEOPLE[2][0]}")
    assert r.status_code == 200, r.text
    assert r.json()["scope_label"] == "1人"
