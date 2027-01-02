"""Bark 推送成功即标记站内信已读

    cd backend && python -m pytest tests/test_bark_auto_read.py -q
"""
import asyncio
import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.background import BackgroundTasks

from app.models import InboxMessage, User
from app.services import bark_service, notify_service
from app.services.notify_service import Recipients

PW = "initpass123"
ADMIN_NO = "2024000001"


@pytest.fixture
def account(backend):
    b = backend(db="bark_auto_read.db", BOOTSTRAP_PASSWORD=PW)
    assert b.login(password=PW).status_code == 200
    r = b.client.post("/api/students", json={
        "student_no": ADMIN_NO, "name": "管理员",
        "id_card": "110101200601010001",
    })
    assert r.status_code == 200, r.text
    assert b.client.post(
        "/api/setup/finish", json={"admin_student_no": ADMIN_NO}
    ).status_code == 200
    b.logout()
    assert b.login(ADMIN_NO, "010001").status_code == 200
    return b


def test_bark_auto_read_setting_requires_bound_device(account):
    b = account
    data = b.client.get("/api/auth/bark").json()
    assert data["bark_key"] == ""
    assert data["auto_read"] is False

    # 未绑定设备 ID 时不能开启
    r = b.client.put("/api/auth/bark", json={"bark_key": "", "auto_read": True})
    assert r.status_code == 400
    assert b.client.get("/api/auth/bark").json()["auto_read"] is False

    r = b.client.put("/api/auth/bark", json={
        "bark_key": "device-key-1", "auto_read": True,
    })
    assert r.status_code == 200, r.text
    data = b.client.get("/api/auth/bark").json()
    assert data["bark_key"] == "device-key-1"
    assert data["auto_read"] is True

    # 旧客户端只传 bark_key：保留原有自动已读设置
    r = b.client.put("/api/auth/bark", json={"bark_key": "device-key-2"})
    assert r.status_code == 200, r.text
    data = b.client.get("/api/auth/bark").json()
    assert data["bark_key"] == "device-key-2"
    assert data["auto_read"] is True

    # 解除绑定会同时关闭自动已读
    r = b.client.put("/api/auth/bark", json={"bark_key": ""})
    assert r.status_code == 200, r.text
    data = b.client.get("/api/auth/bark").json()
    assert data["bark_key"] == ""
    assert data["auto_read"] is False


class _JsonResp:
    def __init__(self, code):
        self.code = code

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps({"code": self.code}).encode()


def test_bark_push_results_modes_falls_back_per_device(monkeypatch):
    sent = []

    def fake_urlopen(request, timeout=0):
        keys = json.loads(request.data.decode())["device_keys"]
        sent.append(keys)
        return _JsonResp(200 if "bad-key" not in keys else 400)

    monkeypatch.setattr(bark_service.urllib.request, "urlopen", fake_urlopen)
    results = bark_service.push_results(
        ["good-key", "bad-key", "good-key"], "标题", "正文"
    )
    assert results == {"good-key": True, "bad-key": False}
    assert sent == [["good-key", "bad-key"], ["good-key"], ["bad-key"]]
    assert bark_service.push(["good-key", "bad-key"], "标题", "正文") is False


def _memory_sessions():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    InboxMessage.__table__.create(engine)
    return sessionmaker(bind=engine)


def _message(db, no, title):
    row = db.query(InboxMessage).filter(
        InboxMessage.student_no == no, InboxMessage.title == title,
    ).order_by(InboxMessage.id.desc()).first()
    return row


def test_deliver_now_marks_only_successful_bark_recipients(monkeypatch):
    Session = _memory_sessions()
    db = Session()
    targets = Recipients(
        bark=["key-a", "key-b"],
        bark_auto_read=[("key-a", "2024000001"), ("key-b", "2024000002")],
        inbox=["2024000001", "2024000002", "2024000003"],
    )
    monkeypatch.setattr(
        notify_service, "bark_push_results",
        lambda keys, title, body, level, page: {"key-a": True, "key-b": False},
    )

    notify_service.deliver_now(db, targets, "请假已通过", "正文")

    assert _message(db, "2024000001", "请假已通过").read_at is not None
    assert _message(db, "2024000002", "请假已通过").read_at is None
    assert _message(db, "2024000003", "请假已通过").read_at is None


def test_notify_background_task_marks_read_after_bark_success(monkeypatch):
    Session = _memory_sessions()
    db = Session()
    targets = Recipients(
        bark=["key-a"],
        bark_auto_read=[("key-a", "2024000001")],
        inbox=["2024000001"],
    )
    monkeypatch.setattr(
        notify_service, "SessionLocal", Session,
    )
    monkeypatch.setattr(
        notify_service, "bark_push_results",
        lambda keys, title, body, level, page: {"key-a": True},
    )

    background = BackgroundTasks()
    notify_service.notify(db, background, targets, "新公告", "正文")
    db.close()
    asyncio.run(background())

    check = Session()
    try:
        assert _message(check, "2024000001", "新公告").read_at is not None
    finally:
        check.close()


def test_notify_does_not_mark_when_setting_is_off(monkeypatch):
    Session = _memory_sessions()
    db = Session()
    targets = Recipients(bark=["key-a"], inbox=["2024000001"])
    monkeypatch.setattr(
        notify_service, "bark_push_results",
        lambda keys, title, body, level, page: {"key-a": True},
    )
    notify_service.deliver_now(db, targets, "普通通知", "正文")
    assert _message(db, "2024000001", "普通通知").read_at is None


def test_bark_targets_carries_auto_read_flag():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    User.__table__.create(engine)
    db = sessionmaker(bind=engine)()
    db.add_all([
        User(student_no="2024000001", password_hash="x", password_salt="y",
             role="student", bark_key="key-a", bark_auto_read=True),
        User(student_no="2024000002", password_hash="x", password_salt="y",
             role="student", bark_key="key-b", bark_auto_read=False),
        User(student_no="2024000003", password_hash="x", password_salt="y",
             role="student", bark_key=None, bark_auto_read=True),
    ])
    db.commit()
    targets = bark_service.bark_targets(db)
    assert [(t.key, t.student_no, t.auto_read) for t in targets] == [
        ("key-a", "2024000001", True),
        ("key-b", "2024000002", False),
    ]
    assert bark_service.bark_keys(db) == ["key-a", "key-b"]
