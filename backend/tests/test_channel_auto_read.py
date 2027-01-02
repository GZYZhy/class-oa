"""PushPlus / Server酱 / 自定义 Webhook 推送成功即标记站内信已读

    cd backend && python -m pytest tests/test_channel_auto_read.py -q
"""

import asyncio

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.background import BackgroundTasks

from app.models import InboxMessage
from app.services import notify_service
from app.services.notify_service import Recipients


def _sessions():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    InboxMessage.__table__.create(engine)
    return sessionmaker(bind=engine)


def _read_at(db, student_no, title):
    row = db.query(InboxMessage).filter(
        InboxMessage.student_no == student_no,
        InboxMessage.title == title,
    ).order_by(InboxMessage.id.desc()).first()
    return row.read_at


def test_deliver_now_marks_only_successful_pushplus_recipients(monkeypatch):
    Session = _sessions()
    db = Session()
    targets = Recipients(
        pushplus=["pp-ok", "pp-bad"],
        pushplus_auto_read=[("pp-ok", "2024000001"), ("pp-bad", "2024000002")],
        inbox=["2024000001", "2024000002", "2024000003"],
    )
    monkeypatch.setattr(
        notify_service, "pushplus_push_results",
        lambda tokens, title, body, level, page: {
            "pp-ok": True, "pp-bad": False,
        },
    )
    notify_service.deliver_now(db, targets, "推送测试", "正文")
    assert _read_at(db, "2024000001", "推送测试") is not None
    assert _read_at(db, "2024000002", "推送测试") is None
    assert _read_at(db, "2024000003", "推送测试") is None


def test_deliver_now_marks_only_successful_serverchan_recipients(monkeypatch):
    Session = _sessions()
    db = Session()
    targets = Recipients(
        serverchan=["sc-bad", "sc-ok"],
        serverchan_auto_read=[("sc-bad", "2024000001"), ("sc-ok", "2024000002")],
        inbox=["2024000001", "2024000002"],
    )
    monkeypatch.setattr(
        notify_service, "serverchan_push_results",
        lambda keys, title, body, level, page: {
            "sc-bad": False, "sc-ok": True,
        },
    )
    notify_service.deliver_now(db, targets, "Server酱测试", "正文")
    assert _read_at(db, "2024000001", "Server酱测试") is None
    assert _read_at(db, "2024000002", "Server酱测试") is not None


def test_deliver_now_marks_only_successful_webhook_recipients(monkeypatch):
    Session = _sessions()
    db = Session()
    targets = Recipients(
        webhook=[
            {"url": "https://hook.example.com/a", "student_no": "2024000001",
             "auto_read": True},
            {"url": "https://hook.example.com/b", "student_no": "2024000002",
             "auto_read": True},
        ],
        webhook_auto_read=[
            ("2024000001", "2024000001"), ("2024000002", "2024000002"),
        ],
        inbox=["2024000001", "2024000002"],
    )
    monkeypatch.setattr(
        notify_service, "webhook_push_results",
        lambda targets, title, body, level, page: {
            "2024000001": True, "2024000002": False,
        },
    )
    notify_service.deliver_now(db, targets, "Webhook测试", "正文")
    assert _read_at(db, "2024000001", "Webhook测试") is not None
    assert _read_at(db, "2024000002", "Webhook测试") is None


def test_background_task_marks_read_for_pushplus_and_webhook(monkeypatch):
    Session = _sessions()
    db = Session()
    targets = Recipients(
        pushplus=["pp-ok"],
        pushplus_auto_read=[("pp-ok", "2024000001")],
        webhook=[{"url": "https://hook.example.com/a", "student_no": "2024000002",
                  "auto_read": True}],
        webhook_auto_read=[("2024000002", "2024000002")],
        inbox=["2024000001", "2024000002"],
    )
    monkeypatch.setattr(notify_service, "SessionLocal", Session)
    monkeypatch.setattr(
        notify_service, "pushplus_push_results",
        lambda tokens, title, body, level, page: {"pp-ok": True},
    )
    monkeypatch.setattr(
        notify_service, "webhook_push_results",
        lambda targets, title, body, level, page: {"2024000002": True},
    )
    background = BackgroundTasks()
    notify_service.notify(db, background, targets, "后台推送", "正文")
    db.close()
    asyncio.run(background())
    check = Session()
    try:
        assert _read_at(check, "2024000001", "后台推送") is not None
        assert _read_at(check, "2024000002", "后台推送") is not None
    finally:
        check.close()
