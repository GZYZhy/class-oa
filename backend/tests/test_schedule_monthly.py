"""按月规则在场次编辑、删除和旧库升级后的行为。"""

import sqlite3
from datetime import datetime

import pytest
from icalendar import Calendar
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.services.schedule_service import list_upcoming_notifications
from tests.test_schedules import ADMIN_NO, ROSTER, _ical_text, _make_schedule, _page_dates, b


def _create_monthly(b, start="2026-01-31"):
    response = b.client.post("/api/schedules", json=_make_schedule(
        title="月末回顾", start=f"{start}T08:00:00", end=f"{start}T09:00:00",
        repeat_type="monthly", repeat_end_date="2026-03-31", notify_enabled=True,
    ))
    assert response.status_code == 200, response.text
    return response.json()["id"]


@pytest.mark.parametrize("method,scope,start,selected,expected_days,march_hour", [
    pytest.param("PUT", "single", "2026-01-31", "2026-01-31",
                 ["2026-01-31", "2026-02-28", "2026-03-31"], 8, id="edit-first"),
    pytest.param("DELETE", "single", "2026-01-31", "2026-01-31",
                 ["2026-02-28", "2026-03-31"], 8, id="delete-first"),
    pytest.param("PUT", "single", "2025-12-31", "2026-01-31",
                 ["2025-12-31", "2026-01-31", "2026-02-28", "2026-03-31"], 8, id="edit-middle"),
    pytest.param("DELETE", "single", "2025-12-31", "2026-01-31",
                 ["2025-12-31", "2026-02-28", "2026-03-31"], 8, id="delete-middle"),
    pytest.param("PUT", "forward", "2026-01-31", "2026-02-28",
                 ["2026-01-31", "2026-02-28", "2026-03-31"], 9, id="edit-from-short-month"),
    pytest.param("PUT", "all", "2026-01-31", "2026-02-28",
                 ["2026-01-31", "2026-02-28", "2026-03-31"], 9, id="edit-all-from-short-month"),
])
def test_monthly_rule_survives_occurrence_changes(b, method, scope, start, selected, expected_days, march_hour):
    endpoint = f"/api/schedules/item/{_create_monthly(b, start)}"
    if method == "DELETE":
        changed = b.client.delete(endpoint, params={"instance_date": selected, "scope": scope})
    else:
        changed = b.client.put(endpoint, params={"instance_date": selected}, json={
            "scope": scope, "start_time": f"{selected}T09:00:00", "end_time": f"{selected}T10:00:00",
        })
    assert changed.status_code == 200, changed.text

    result = b.client.get("/api/schedules", params={"start_date": start, "end_date": "2026-03-31"})
    assert result.status_code == 200, result.text
    page = {item["instance_date"]: datetime.fromisoformat(item["start_time"]) for item in result.json()}
    assert sorted(page) == expected_days
    assert page["2026-03-31"].hour == march_hour
    events = Calendar.from_ical(_ical_text(b)).walk("VEVENT")
    # DTSTART 带 TZID 解出来是上海时区的 aware 时间，和页面本地时间比时去掉时区
    feed_starts = [event.decoded("DTSTART").replace(tzinfo=None) for event in events]
    assert sorted(feed_starts) == sorted(page.values())

    engine = create_engine(f"sqlite:///{b.db}")
    try:
        with Session(engine) as db:
            reminders = list_upcoming_notifications(db, datetime(2026, 3, 28), datetime(2026, 4, 1))
            assert [notify_at for _, _, notify_at in reminders] == [datetime(2026, 3, 31, march_hour - 1, 50)]
    finally:
        engine.dispose()


def test_monthly_rule_changes_when_user_moves_future_occurrences(b):
    schedule_id = _create_monthly(b)
    changed = b.client.put(
        f"/api/schedules/item/{schedule_id}", params={"instance_date": "2026-02-28"},
        json={"scope": "forward", "start_time": "2026-02-25T10:00:00", "end_time": "2026-02-25T11:00:00"},
    )
    assert changed.status_code == 200, changed.text
    assert _page_dates(b, "2026-01-31", "2026-03-31")["月末回顾"] == [
        "2026-01-31", "2026-02-25", "2026-03-25",
    ]


def test_legacy_monthly_rule_keeps_its_start_day_after_upgrade(b, backend):
    schedule_id = _create_monthly(b)
    old_db = b.db.parent / "old-schedule-rules.db"
    with sqlite3.connect(b.db) as source, sqlite3.connect(old_db) as target:
        source.backup(target)
        target.execute("ALTER TABLE schedules DROP COLUMN repeat_month_day")

    upgraded = backend(db=old_db.name)
    assert upgraded.rows("SELECT repeat_month_day FROM schedules WHERE id = ?", schedule_id) == [(None,)]
    assert upgraded.login(ADMIN_NO, ROSTER[0][2]).status_code == 200
    deleted = upgraded.client.delete(
        f"/api/schedules/item/{schedule_id}", params={"instance_date": "2026-01-31", "scope": "single"},
    )
    assert deleted.status_code == 200, deleted.text
    assert _page_dates(upgraded, "2026-02-01", "2026-03-31")["月末回顾"] == [
        "2026-02-28", "2026-03-31",
    ]
