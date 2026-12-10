"""建日程时顺带建一场配套签到：默认值、范围与日程一致、失败不影响日程。"""

from datetime import datetime, timedelta

from tests.test_schedules import b, _make_schedule, ROSTER


def _future(hour=18):
    return (datetime.now() + timedelta(days=7)).replace(
        hour=hour, minute=0, second=0, microsecond=0
    )


def test_companion_checkin_uses_schedule_defaults(b):
    start = _future()
    created = b.client.post(
        "/api/schedules",
        json=_make_schedule(
            title="晚自习", start=start.isoformat(),
            end=(start + timedelta(hours=1)).isoformat(),
            target_all=True, with_checkin=True,
        ),
    )
    assert created.status_code == 200, created.text
    checkin = created.json()["checkin"]
    assert checkin and checkin["error"] == "", checkin
    assert checkin["code"]

    detail = b.client.get(f"/api/checkins/{checkin['id']}")
    assert detail.status_code == 200, detail.text
    payload = detail.json()

    # 标题同日程、备注空、固定链接、开始取日程前 10 分钟、截止取日程时刻
    assert payload["title"] == "晚自习"
    assert payload["remark"] == ""
    assert payload["mode"] == "fixed"
    assert payload["end_at"].startswith(start.strftime("%Y-%m-%dT%H:%M"))
    assert payload["start_at"].startswith(
        (start - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M")
    )
    # 宽限与迟到各 5 分钟，提醒开启，不要照片
    assert payload["grace_minutes"] == 5
    assert payload["late_minutes"] == 5
    assert payload["notify_on_start"] is True
    assert payload["require_photo"] is False
    assert payload["location"] is None
    # 范围与日程一致：全体三个人
    assert payload["target_count"] == len(ROSTER)


def test_companion_checkin_can_be_overridden(b):
    start = _future()
    created = b.client.post(
        "/api/schedules",
        json=_make_schedule(
            title="晨跑", start=start.isoformat(),
            end=(start + timedelta(hours=1)).isoformat(),
            target_all=True, with_checkin=True,
            checkin={
                "title": "晨跑签到", "remark": "操场集合",
                "mode": "rolling", "qr_interval": 20,
                "grace_minutes": 0, "late_minutes": 0,
                "notify_on_start": False, "require_photo": True,
            },
        ),
    )
    assert created.status_code == 200, created.text
    payload = b.client.get(f"/api/checkins/{created.json()['checkin']['id']}").json()
    assert payload["title"] == "晨跑签到"
    assert payload["remark"] == "操场集合"
    assert payload["mode"] == "rolling"
    assert payload["qr_interval"] == 20
    assert payload["grace_minutes"] == 0
    assert payload["notify_on_start"] is False
    assert payload["require_photo"] is True


def test_companion_checkin_links_the_schedule(b):
    start = _future()
    created = b.client.post(
        "/api/schedules",
        json=_make_schedule(
            title="主题团日", start=start.isoformat(),
            end=(start + timedelta(hours=1)).isoformat(),
            target_all=True, with_checkin=True,
        ),
    )
    event = created.json()
    day = event["instance_date"]
    detail = b.client.get(
        f"/api/schedules/item/{event['id']}/related",
        params={"instance_date": day},
    )
    assert detail.status_code == 200, detail.text
    kinds = {(item["kind"], item["id"]) for item in detail.json()}
    assert ("checkin", event["checkin"]["id"]) in kinds


def test_companion_checkin_skipped_for_all_day(b):
    created = b.client.post(
        "/api/schedules",
        json=_make_schedule(
            title="元旦", all_day=True,
            start="2026-12-31T00:00:00", end="2026-12-31T00:00:00",
            target_all=True, with_checkin=True,
        ),
    )
    assert created.status_code == 200, created.text
    checkin = created.json()["checkin"]
    # 全天日程没有时刻，卡不出「开始前十分钟」：日程照建，签到跳过并说明
    assert checkin and checkin["error"]


def test_companion_checkin_failure_keeps_schedule(b):
    # 日程时间在过去：签到会被「截止时间必须晚于当前时间」挡下
    past = (datetime.now() - timedelta(days=3)).replace(
        hour=18, minute=0, second=0, microsecond=0
    )
    created = b.client.post(
        "/api/schedules",
        json=_make_schedule(
            title="补录日程", start=past.isoformat(),
            end=(past + timedelta(hours=1)).isoformat(),
            target_all=True, with_checkin=True,
        ),
    )
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["id"] > 0          # 日程仍然建成
    assert body["checkin"]["error"]
