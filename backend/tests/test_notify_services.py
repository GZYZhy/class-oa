"""通知渠道单元测试：请求头安全、域名白名单、新渠道载荷、全局 webhook

    cd backend && python -m pytest tests/test_notify_services.py -q
"""

import json
from urllib.parse import parse_qs

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.models import PushSubscription, Student, User
from app.services import (
    bark_service,
    email_service,
    notify_service,
    pushplus_service,
    serverchan_service,
    webhook_service,
)
from app.utils.url_guard import (
    host_in_webhook_domains,
    is_allowed_webhook_url,
    normalize_webhook_domains,
)


class _Resp:
    def __init__(self, payload, status=200):
        self._body = json.dumps(payload).encode()
        self._status = status

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self._body

    @property
    def status(self):
        return self._status


# ---------- 域名白名单 ----------

def test_normalize_domains_and_match_subdomains():
    raw = "Example.COM, *.foo.org\nhttps://bar.net/path；baz.cn"
    normalized = normalize_webhook_domains(raw)
    assert normalized == "example.com\nfoo.org\nbar.net\nbaz.cn"
    assert host_in_webhook_domains("a.example.com", normalized)
    assert host_in_webhook_domains("example.com", normalized)
    assert host_in_webhook_domains("a.foo.org", normalized)
    assert not host_in_webhook_domains("notexample.com", normalized)
    assert not host_in_webhook_domains("example.com.evil.net", normalized)
    assert host_in_webhook_domains("anything.example", ""), "空白名单默认全部放通"


def test_invalid_domain_whitelist_rejected():
    for bad in ["bad_domain", "http://", "a..b", "-bad.com", "a.com:8080"]:
        with pytest.raises(ValueError):
            normalize_webhook_domains(bad)


def test_url_guard_applies_whitelist():
    allowed, _ = is_allowed_webhook_url("https://1.1.1.1/hook", resolve=False)
    assert allowed, "空白名单仍然允许公网 IP"
    allowed, reason = is_allowed_webhook_url(
        "https://1.1.1.1/hook", resolve=False, domains="example.com",
    )
    assert not allowed and "白名单" in reason
    allowed, reason = is_allowed_webhook_url(
        "https://sub.example.com/hook", resolve=False, domains="example.com",
    )
    assert allowed and reason == ""


# ---------- 自定义请求头安全 ----------

def test_headers_round_trip_and_validation():
    parsed = webhook_service.parse_headers(
        '{"Authorization": "Bearer abc", "X-Request-Id": "123"}'
    )
    assert parsed == {"Authorization": "Bearer abc", "X-Request-Id": "123"}
    assert webhook_service.parse_headers("") == {}
    for bad in [
        "not json",
        "[]",
        '{"X": 1}',
        '{"Host": "evil.com"}',
        '{"Content-Type": "text/plain"}',
        '{"Proxy-Authorization": "x"}',
        '{"X-Bad": "a\\r\\nb"}',
        '{"X-Bad": "中文"}',
        '{"X": "a", "x": "b"}',
        json.dumps({f"X-{i}": "v" for i in range(21)}),
        json.dumps({"X-Long": "a" * 1025}),
    ]:
        assert webhook_service.check_headers(bad), f"应当拒绝：{bad[:40]}"


# ---------- Webhook 发送载荷 ----------

def test_webhook_send_uses_custom_headers_and_profile_context(monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "https://oa.example.com")
    monkeypatch.setattr(
        webhook_service, "is_allowed_webhook_url", lambda url, **kw: (True, ""),
    )
    captured = {}

    class FakeOpener:
        def open(self, request, timeout=0):
            captured["url"] = request.full_url
            captured["headers"] = {k.lower(): v for k, v in request.header_items()}
            captured["body"] = json.loads(request.data.decode("utf-8"))
            return _Resp({})

    monkeypatch.setattr(webhook_service, "_OPENER", FakeOpener())
    target = {
        "url": "https://hook.example.com/notify",
        "template": {
            "text": "{{title}}",
            "who": "{{name}}/{{student_no}}/{{phone}}/{{email}}/{{qq}}",
        },
        "headers": {"Authorization": "Bearer secret", "X-Test": "1"},
        "context": webhook_service.profile_context(
            "2024000001", "张三", "13800138000", "a@example.com", "10001",
        ),
    }
    assert webhook_service.push([target], "标题", "正文", page="/leave") is True
    assert captured["url"] == "https://hook.example.com/notify"
    assert captured["headers"]["authorization"] == "Bearer secret"
    assert captured["headers"]["x-test"] == "1"
    assert captured["headers"]["content-type"] == "application/json; charset=utf-8"
    assert captured["body"]["text"] == "标题"
    assert captured["body"]["who"] == "张三/2024000001/13800138000/a@example.com/10001"


def test_webhook_success_requires_http_200(monkeypatch):
    monkeypatch.setattr(
        webhook_service, "is_allowed_webhook_url", lambda url, **kw: (True, ""),
    )
    for code in (201, 202, 204, 301):
        monkeypatch.setattr(
            webhook_service, "_OPENER",
            type("FakeOpener", (), {
                "open": lambda self, request, timeout=0, _c=code: _Resp({}, status=_c)
            })(),
        )
        target = {"url": "https://hook.example.com/x", "template": {}, "headers": {}}
        assert webhook_service.push([target], "标题", "正文") is False, code
    monkeypatch.setattr(
        webhook_service, "_OPENER",
        type("FakeOpener", (), {"open": lambda self, request, timeout=0: _Resp({}, status=200)})(),
    )
    assert webhook_service.push([target], "标题", "正文") is True


def test_default_global_template_renders_all_profile_fields(monkeypatch):
    # 显式钉住站点地址：CI 环境没有本地 .env，否则 page 占位符会是空串
    monkeypatch.setattr(settings, "public_base_url", "https://oa.example.com")
    ctx = webhook_service._context(
        "通知", "正文", "/page",
        webhook_service.profile_context(
            "2024000001", "张三", "13800138000", "a@example.com", "10001",
        ),
    )
    rendered = webhook_service._render(
        webhook_service.DEFAULT_GLOBAL_TEMPLATE, ctx,
    )
    assert rendered["student"] == {
        "name": "张三", "student_no": "2024000001", "phone": "13800138000",
        "email": "a@example.com", "qq": "10001",
    }
    assert rendered["page"] == "https://oa.example.com/#/page" or rendered["page"].endswith("/#/page")


# ---------- PushPlus / Server酱 发送 ----------

def test_pushplus_push_payload_and_success(monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "https://oa.example.com")
    captured = {}

    def fake_urlopen(request, timeout=0):
        captured["url"] = request.full_url
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return _Resp({"code": 200, "msg": "请求成功"})

    monkeypatch.setattr(pushplus_service.urllib.request, "urlopen", fake_urlopen)
    assert pushplus_service.push(["token123456"], "标题", "正文", page="/x") is True
    assert captured["url"] == pushplus_service.API_URL
    assert captured["payload"]["token"] == "token123456"
    assert captured["payload"]["title"] == "标题"
    assert "正文" in captured["payload"]["content"]
    assert "https://oa.example.com/#/x" in captured["payload"]["content"]


def test_pushplus_push_reports_failure(monkeypatch):
    monkeypatch.setattr(
        pushplus_service.urllib.request, "urlopen",
        lambda request, timeout=0: _Resp({"code": 999, "msg": "token 无效"}),
    )
    assert pushplus_service.push(["bad-token"], "标题", "正文") is False


def test_serverchan_push_payload_and_success(monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "https://oa.example.com")
    captured = {}

    def fake_urlopen(request, timeout=0):
        captured["url"] = request.full_url
        captured["form"] = parse_qs(request.data.decode("utf-8"))
        return _Resp({"code": 0, "message": ""})

    monkeypatch.setattr(serverchan_service.urllib.request, "urlopen", fake_urlopen)
    assert serverchan_service.push(["SCT123456Tabcdef"], "标题", "正文", page="/y") is True
    assert captured["url"] == "https://sctapi.ftqq.com/SCT123456Tabcdef.send"
    assert captured["form"]["title"] == ["标题"]
    assert "正文" in captured["form"]["desp"][0]
    assert "https://oa.example.com/#/y" in captured["form"]["desp"][0]


def test_serverchan_push_reports_failure(monkeypatch):
    monkeypatch.setattr(
        serverchan_service.urllib.request, "urlopen",
        lambda request, timeout=0: _Resp({"code": 40001, "message": "bad key"}),
    )
    assert serverchan_service.push(["SCTbad"], "标题", "正文") is False


# ---------- 全局开关与全局 webhook 收件人 ----------

def _db_with_users():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    User.__table__.create(engine)
    Student.__table__.create(engine)
    db = sessionmaker(bind=engine)()
    db.add_all([
        User(student_no="2024000001", password_hash="x", password_salt="y",
             role="student", bark_key="bark-1", notify_email_enabled=True,
             notify_email="me@example.com", pushplus_token="pp-token-1",
             serverchan_key="SCTkey-1", webhook_enabled=True,
             webhook_url="https://hook.example.com/u",
             webhook_template='{"name":"{{name}}","qq":"{{qq}}"}',
             webhook_headers='{"Authorization": "Bearer u"}',
             pushplus_auto_read=True, serverchan_auto_read=True,
             webhook_auto_read=True),
        User(student_no="external", password_hash="x", password_salt="y",
             role="student", is_external=True, display_name="外聘",
             pushplus_token="pp-token-2", serverchan_key="SCTkey-2",
             webhook_enabled=True, webhook_url="https://hook.example.com/e"),
    ])
    db.add(Student(
        student_no="2024000001", name="张三", phone="13800138000",
        email="a@example.com", qq="10001", class_name="测试班",
    ))
    db.commit()
    return db


def test_channel_targets_respect_global_switches(monkeypatch):
    db = _db_with_users()
    monkeypatch.setattr(settings, "notify_bark_enabled", False)
    monkeypatch.setattr(settings, "notify_pushplus_enabled", False)
    monkeypatch.setattr(settings, "notify_serverchan_enabled", False)
    monkeypatch.setattr(settings, "notify_webhook_enabled", False)
    monkeypatch.setattr(settings, "notify_email_enabled", False)

    assert bark_service.bark_targets(db) == []
    assert pushplus_service.pushplus_targets(db) == []
    assert serverchan_service.serverchan_targets(db) == []
    assert webhook_service.webhook_targets(db) == []
    assert email_service.email_recipients(db) == []


def test_webhook_targets_carry_headers_and_profile(monkeypatch):
    db = _db_with_users()
    monkeypatch.setattr(settings, "notify_webhook_enabled", True)
    targets = webhook_service.webhook_targets(db)
    assert len(targets) == 2
    first = next(t for t in targets if "2024000001" in t["context"]["student_no"])
    assert first["headers"] == {"Authorization": "Bearer u"}
    assert first["context"]["name"] == "张三"
    assert first["context"]["qq"] == "10001"
    assert first["student_no"] == "2024000001"
    assert first["auto_read"] is True
    external = next(t for t in targets if t["context"]["student_no"] == "external")
    assert external["context"]["name"] == "外聘"


def test_global_webhook_targets_skip_external_and_bypass_switch(monkeypatch):
    db = _db_with_users()
    # 全局 Webhook 不受 Webhook 全局开关限制，关闭时仍应生成目标
    monkeypatch.setattr(settings, "notify_webhook_enabled", False)
    monkeypatch.setattr(settings, "notify_global_webhook_url", "https://global.example.com/hook")
    monkeypatch.setattr(settings, "notify_global_webhook_template", "")
    monkeypatch.setattr(
        settings, "notify_global_webhook_headers",
        '{"Authorization": "Bearer global", "X-Source": "oa"}',
    )
    targets = webhook_service.global_webhook_targets(db, ["2024000001", "external"])
    assert len(targets) == 1
    target = targets[0]
    assert target["url"] == "https://global.example.com/hook"
    assert target["template"] == webhook_service.DEFAULT_GLOBAL_TEMPLATE
    assert target["headers"] == {"Authorization": "Bearer global", "X-Source": "oa"}
    assert target["skip_domain_whitelist"] is True
    assert target["context"] == {
        "name": "张三", "student_no": "2024000001", "phone": "13800138000",
        "email": "a@example.com", "qq": "10001",
    }


def test_webhook_send_applies_whitelist_only_to_personal(monkeypatch):
    monkeypatch.setattr(settings, "notify_webhook_domains", "allowed.example.com")
    monkeypatch.setattr(webhook_service, "_OPENER", type(
        "FakeOpener", (), {"open": lambda self, request, timeout=0: _Resp({})}
    )())
    seen = []

    def fake_check(url, **kw):
        seen.append(kw.get("domains"))
        return True, ""

    monkeypatch.setattr(webhook_service, "is_allowed_webhook_url", fake_check)
    personal = {
        "url": "https://other.example.com/p", "template": {}, "headers": {},
        "context": {},
    }
    global_target = {
        "url": "https://other.example.com/g", "template": {}, "headers": {"X-G": "1"},
        "context": {}, "skip_domain_whitelist": True,
    }
    assert webhook_service.push([personal, global_target], "标题", "正文") is True
    assert seen == ["allowed.example.com", ""]


def test_recipients_build_global_webhook_from_real_database(monkeypatch):
    db = _db_with_users()
    PushSubscription.__table__.create(db.get_bind())
    monkeypatch.setattr(settings, "notify_webhook_enabled", False)
    monkeypatch.setattr(settings, "notify_global_webhook_url", "https://global.example.com/hook")
    monkeypatch.setattr(settings, "notify_global_webhook_template", "")
    monkeypatch.setattr(settings, "notify_global_webhook_headers", "")
    monkeypatch.setattr(notify_service, "smtp_enabled", lambda: False)
    targets = notify_service.recipients(db)
    # 站内信里两个账号都有（包括域外账号），但全局 webhook 只给有学生档案的账号发
    assert set(targets.inbox) == {"2024000001", "external"}
    assert len(targets.global_webhook) == 1
    assert targets.global_webhook[0]["context"]["name"] == "张三"
    assert targets.global_webhook[0]["context"]["student_no"] == "2024000001"


def test_recipients_include_new_channels_and_global_webhook(monkeypatch):
    monkeypatch.setattr(notify_service, "bark_targets", lambda db, **kw: [])
    monkeypatch.setattr(notify_service, "web_subscriptions", lambda db, **kw: [])
    monkeypatch.setattr(notify_service, "pushplus_targets", lambda db, **kw: [
        pushplus_service.PushplusTarget("pp", "2024000001", True),
    ])
    monkeypatch.setattr(notify_service, "serverchan_targets", lambda db, **kw: [
        serverchan_service.ServerchanTarget("sc", "2024000001", True),
    ])
    monkeypatch.setattr(notify_service, "webhook_targets", lambda db, **kw: [
        {"url": "u", "student_no": "2024000001", "auto_read": True},
    ])
    monkeypatch.setattr(notify_service, "global_webhook_targets", lambda db, inbox=None: [{"url": "g"}])
    monkeypatch.setattr(notify_service, "email_targets", lambda db, **kw: [])
    monkeypatch.setattr(notify_service, "recipient_nos", lambda db, **kw: ["2024000001"])
    monkeypatch.setattr(notify_service, "smtp_enabled", lambda: False)
    targets = notify_service.recipients(None)
    assert targets.pushplus == ["pp"]
    assert targets.serverchan == ["sc"]
    assert targets.pushplus_auto_read == [("pp", "2024000001")]
    assert targets.serverchan_auto_read == [("sc", "2024000001")]
    assert targets.webhook_auto_read == [("2024000001", "2024000001")]
    assert targets.global_webhook == [{"url": "g"}]
    assert targets.webhook == [{"url": "u", "student_no": "2024000001", "auto_read": True}]
    assert bool(targets) is True
    assert targets.inbox == ["2024000001"]


def test_pushplus_and_serverchan_targets_carry_auto_read_flag(monkeypatch):
    db = _db_with_users()
    monkeypatch.setattr(settings, "notify_pushplus_enabled", True)
    monkeypatch.setattr(settings, "notify_serverchan_enabled", True)
    pp = pushplus_service.pushplus_targets(db)
    sc = serverchan_service.serverchan_targets(db)
    assert [(t.token, t.student_no, t.auto_read) for t in pp] == [
        ("pp-token-1", "2024000001", True),
        ("pp-token-2", "external", False),
    ]
    assert [(t.key, t.student_no, t.auto_read) for t in sc] == [
        ("SCTkey-1", "2024000001", True),
        ("SCTkey-2", "external", False),
    ]
