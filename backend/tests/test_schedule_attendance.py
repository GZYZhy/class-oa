"""考勤创建关联日程：具体发生日、同源参与范围、权限和删除。"""

from datetime import datetime, timedelta
from tests.test_schedules import b, as_student, _make_schedule, ROSTER


def test_attendance_and_checkin_link_to_one_schedule_occurrence(b):
    start = (datetime.now() + timedelta(days=7)).replace(
        hour=18, minute=0, second=0, microsecond=0
    )
    day = start.date().isoformat()
    following = (start + timedelta(days=7)).date().isoformat()
    created = b.client.post(
        "/api/schedules",
        json=_make_schedule(
            title="晚自习",
            start=start.isoformat(),
            end=(start + timedelta(hours=1)).isoformat(),
            target_all=True,
            repeat_type="weekly",
            repeat_end_date=following,
        ),
    )
    assert created.status_code == 200, created.text
    event = created.json()
    options = b.client.get("/api/schedules/attendance-options", params={"day": day})
    assert options.status_code == 200, options.text
    assert len(options.json()) == 1
    assert set(options.json()[0]["target_student_nos"]) == {no for no, _, _ in ROSTER}
    ref = {"schedule_id": event["id"], "instance_date": day}
    records = [
        {"student_no": no, "name": name, "status": "present"}
        for no, name, _ in ROSTER[:2]
    ]
    attendance = b.client.post(
        "/api/attendance",
        json={
            "scope": "日程范围",
            "remark": "晚自习点名",
            "records": records,
            "schedule": ref,
        },
    )
    assert attendance.status_code == 200, attendance.text
    rid = attendance.json()["id"]
    checkin = b.client.post(
        "/api/checkins",
        json={
            "title": "晚自习",
            "start_at": (start - timedelta(minutes=10)).isoformat(),
            "end_at": start.isoformat(),
            "targets": [no for no, _, _ in ROSTER],
            "grace_minutes": 5,
            "late_minutes": 5,
            "schedule": ref,
        },
    )
    assert checkin.status_code == 200, checkin.text
    cid = checkin.json()["id"]
    endpoint = f"/api/schedules/item/{event['id']}/related"
    related = b.client.get(endpoint, params={"instance_date": day}).json()
    assert {(item["kind"], item["id"]) for item in related} == {
        ("attendance", rid),
        ("checkin", cid),
    }
    own = next(item for item in related if item["kind"] == "attendance")
    assert own["url"] == f"/#/attendance?record={rid}"
    assert own["scope_warning"]
    assert b.client.get(endpoint, params={"instance_date": following}).json() == []
    assert (
        b.client.get(endpoint).json() == []
    )  # 没指定日期，不能把单次考勤挂到整个系列。
    for index in (1, 2):
        client = as_student(b, index)
        try:
            assert (
                client.get(
                    "/api/schedules/attendance-options", params={"day": day}
                ).status_code
                == 403
            )
            schedule = client.get(
                "/api/schedules", params={"start_date": day, "end_date": day}
            ).json()[0]
            items = client.get(
                f"/api/schedules/item/{schedule['id']}/related",
                params={"instance_date": day},
            ).json()
            row = next(item for item in items if item["kind"] == "attendance")
            if index == 1:
                assert row["hint"] == "到" and row["url"] == "/#/my-info?tab=attendance"
            else:
                assert (
                    row["unavailable"]
                    and row["title"] != "晚自习点名"
                    and "url" not in row
                )
        finally:
            client.close()
    # 模板编号被复用为其他日程时，不能把旧同源日程的考勤串过去。
    b.run(
        "UPDATE schedules SET source_series_id='replacement-series' WHERE id=?",
        event["id"],
    )
    assert b.client.get(endpoint, params={"instance_date": day}).json() == []
    # 非发生日与不存在的日程不能创建挂错的关联，也不会留下半条考勤。
    count = b.rows("SELECT count(*) FROM attendance_records")[0][0]
    bad = b.client.post(
        "/api/attendance",
        json={
            "scope": "全班",
            "records": records,
            "schedule": {
                "schedule_id": event["id"],
                "instance_date": (start + timedelta(days=1)).date().isoformat(),
            },
        },
    )
    assert bad.status_code == 400, bad.text
    assert b.rows("SELECT count(*) FROM attendance_records")[0][0] == count
    assert b.client.delete(f"/api/attendance/{rid}").status_code == 200
    assert b.rows("SELECT count(*) FROM schedule_attendance_links")[0][0] == 1
    assert b.client.delete(f"/api/checkins/{cid}").status_code == 200
    assert b.rows("SELECT count(*) FROM schedule_attendance_links")[0][0] == 0
