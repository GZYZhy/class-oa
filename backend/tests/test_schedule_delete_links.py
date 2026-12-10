"""删日程与关联考勤的牵连：默认只解关联，明确要求才连带删除。

对应的口径：
- 删日程 → 询问是否连带删签到/考勤；不删则它们照旧可用，只把关联行清掉
- 删考勤/签到 → 反过来不问日程，日程不动
"""

from datetime import datetime, timedelta

from tests.test_schedules import b, _make_schedule, ROSTER


def _future(hour=18):
    return (datetime.now() + timedelta(days=7)).replace(
        hour=hour, minute=0, second=0, microsecond=0
    )


def _create_with_checkin(b, title="晚自习"):
    start = _future()
    resp = b.client.post(
        "/api/schedules",
        json=_make_schedule(
            title=title, start=start.isoformat(),
            end=(start + timedelta(hours=1)).isoformat(),
            target_all=True, with_checkin=True,
        ),
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_links_endpoint_reports_checkin(b):
    event = _create_with_checkin(b)
    resp = b.client.get(
        f"/api/schedules/item/{event['id']}/attendance-links",
        params={"instance_date": event["instance_date"]},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body["checkins"]) == 1
    assert body["checkins"][0]["id"] == event["checkin"]["id"]
    # 签到还没结算，此时不该多出一条考勤
    assert body["attendances"] == []


def test_delete_schedule_keeps_checkin_but_drops_link(b):
    event = _create_with_checkin(b)
    checkin_id = event["checkin"]["id"]

    resp = b.client.delete(
        f"/api/schedules/item/{event['id']}",
        params={"instance_date": event["instance_date"], "scope": "all"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["attendance_removed"] == 0

    # 签到还在，分享页还能打开
    detail = b.client.get(f"/api/checkins/{checkin_id}")
    assert detail.status_code == 200, detail.text
    # 日程没了，关联行也清干净了（不留指向不存在日程的孤儿行）
    links = b.client.get(
        f"/api/schedules/item/{event['id']}/attendance-links",
        params={"instance_date": event["instance_date"]},
    )
    assert links.status_code == 404


def test_delete_schedule_with_attendance_flag_removes_checkin(b):
    event = _create_with_checkin(b)
    checkin_id = event["checkin"]["id"]

    resp = b.client.delete(
        f"/api/schedules/item/{event['id']}",
        params={
            "instance_date": event["instance_date"],
            "scope": "all",
            "delete_attendance": True,
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["attendance_removed"] == 1

    # 签到被一起删掉了
    assert b.client.get(f"/api/checkins/{checkin_id}").status_code == 404


def test_delete_checkin_leaves_schedule_alone(b):
    event = _create_with_checkin(b, "晨跑")
    checkin_id = event["checkin"]["id"]

    resp = b.client.delete(f"/api/checkins/{checkin_id}")
    assert resp.status_code == 200, resp.text

    # 日程不受影响，仍然能被列出来
    listed = b.client.get(
        "/api/schedules",
        params={"start_date": event["instance_date"], "end_date": event["instance_date"]},
    )
    assert listed.status_code == 200, listed.text
    titles = [item["title"] for item in listed.json()]
    assert "晨跑" in titles
