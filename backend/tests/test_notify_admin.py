"""管理员「消息通知」页签与个人渠道接口的集成测试

    cd backend && python -m pytest tests/test_notify_admin.py -q
"""

import pytest

PW = "initpass123"
ADMIN_NO = "2024000001"
STUDENT_NO = "2024000002"


@pytest.fixture
def b(backend):
    inst = backend(
        db="notify-admin.db",
        BOOTSTRAP_PASSWORD=PW,
        SMTP_HOST="", SMTP_PORT="0", SMTP_SECURITY="ssl",
        SMTP_USER="", SMTP_PASSWORD="", SMTP_FROM="",
    )
    assert inst.login(password=PW).status_code == 200
    r = inst.client.post("/api/students", json={
        "student_no": ADMIN_NO, "name": "管理员",
        "id_card": "110101200601010001",
    })
    assert r.status_code == 200, r.text
    r = inst.client.post("/api/setup/finish", json={"admin_student_no": ADMIN_NO})
    assert r.status_code == 200, r.text
    inst.logout()
    assert inst.login(ADMIN_NO, "010001").status_code == 200
    r = inst.client.post("/api/students", json={
        "student_no": STUDENT_NO, "name": "张三",
        "id_card": "110101200602020002",
    })
    assert r.status_code == 200, r.text
    return inst


def _payload(**overrides):
    data = {
        "email_enabled": True,
        "bark_enabled": True,
        "webhook_enabled": True,
        "pushplus_enabled": True,
        "serverchan_enabled": True,
        "weather_enabled": True,
        "webhook_domains": "",
        "global_webhook_url": "",
        "global_webhook_template": "",
        "global_webhook_headers": "",
    }
    data.update(overrides)
    return data


def _settings(b):
    r = b.client.get("/api/admin/notify-settings")
    assert r.status_code == 200, r.text
    return r.json()


def _save(b, **overrides):
    return b.client.put("/api/admin/notify-settings", json=_payload(**overrides))


def test_settings_shape_and_switches(b):
    data = _settings(b)
    assert data["email"] == {
        "enabled": True, "enabled_users": 0, "total_users": 2, "smtp_enabled": False,
    }
    assert data["bark"]["total_users"] == 2
    assert data["browser"] == {
        "enabled_users": 0, "subscriptions": 0, "total_users": 2,
    }
    assert data["webhook"]["placeholders"] == [
        "title", "content", "page", "time", "name", "student_no", "phone", "email", "qq",
    ]
    assert "{{name}}" in data["webhook"]["default_global_template"]
    assert "{{qq}}" in data["webhook"]["default_global_template"]
    assert data["webhook"]["global_headers"] == ""
    weather = data["weather"]
    assert weather["enabled"] is True
    assert weather["enabled_users"] == 0 and weather["total_users"] == 2
    assert weather["defaults"]["conditions"] == ["rain"]
    assert weather["defaults"]["window"] == "tomorrow"
    assert {item["code"] for item in weather["available_conditions"]} >= {
        "rain", "snow", "storm", "heat", "cold", "wind", "alert",
    }
    assert {item["code"] for item in weather["windows"]} == {
        "today", "tomorrow", "next24h",
    }

    r = _save(
        b,
        email_enabled=False, bark_enabled=False, webhook_enabled=False,
        pushplus_enabled=False, serverchan_enabled=False, weather_enabled=False,
    )
    assert r.status_code == 200, r.text
    data = r.json()
    for key in ("email", "bark", "webhook", "pushplus", "serverchan", "weather"):
        assert data[key]["enabled"] is False

    assert b.client.get("/api/auth/email-notify").json()["available"] is False
    assert b.client.get("/api/auth/pushplus").json()["available"] is False
    assert b.client.get("/api/auth/serverchan").json()["available"] is False
    assert b.client.get("/api/auth/webhook").json()["available"] is False
    assert b.client.get("/api/weather/notify").json()["available"] is False

    logs = b.rows(
        "SELECT detail FROM operation_logs WHERE action = ? ORDER BY id DESC LIMIT 1",
        "修改消息通知设置",
    )
    assert logs and "邮件通知全局开关" in logs[0][0]

    # 全局配置接口里仍能看到这一组（供 runtime_config 统一管理），前端全局配置页会跳过它
    config = b.client.get("/api/admin/ops/config").json()
    assert "消息通知" in config["groups"]
    assert any(f["key"] == "notify_email_enabled" for f in config["fields"])


def test_global_webhook_and_domain_whitelist_validation(b):
    r = _save(b, webhook_domains="bad_domain")
    assert r.status_code == 400
    assert "域名白名单" in r.json()["detail"]

    r = _save(b, webhook_domains="Example.com, *.foo.org")
    assert r.status_code == 200, r.text
    assert r.json()["webhook"]["domains"] == "example.com\nfoo.org"

    # 全局 Webhook 不受白名单和 Webhook 全局开关限制，并允许配置请求头
    template = '{"name":"{{name}}","no":"{{student_no}}","phone":"{{phone}}","email":"{{email}}","qq":"{{qq}}","title":"{{title}}"}'
    headers = '{"Authorization": "Bearer global", "X-Source": "oa"}'
    r = _save(
        b, webhook_enabled=False, webhook_domains="example.com",
        global_webhook_url="https://1.1.1.1/hook",
        global_webhook_template=template,
        global_webhook_headers=headers,
    )
    assert r.status_code == 200, r.text
    webhook = r.json()["webhook"]
    assert webhook["global_url"] == "https://1.1.1.1/hook"
    assert webhook["global_template"] == template
    assert webhook["global_headers"] == headers
    assert webhook["domains"] == "example.com"
    assert webhook["enabled"] is False

    r = _save(b, global_webhook_url="http://1.1.1.1/hook")
    assert r.status_code == 400
    assert "https://" in r.json()["detail"]

    r = _save(b, global_webhook_template="[]")
    assert r.status_code == 400
    assert "全局 Webhook 模板" in r.json()["detail"]

    r = _save(b, global_webhook_template="{bad json")
    assert r.status_code == 400
    assert "全局 Webhook 模板" in r.json()["detail"]

    for bad in [
        '{"Host": "evil.example"}',
        '{"Content-Type": "text/plain"}',
        '{"X-Test": "a\\r\\nb"}',
        '["not", "object"]',
        '{"X-Test": 1}',
    ]:
        r = _save(b, global_webhook_headers=bad)
        assert r.status_code == 400, f"全局请求头 {bad} 应被拒绝"
        assert "全局 Webhook 请求头" in r.json()["detail"]


def test_email_force_and_revoke_all_browser_subscriptions(b):
    b.run("UPDATE users SET notify_email_enabled = 1 WHERE student_no = ?", ADMIN_NO)
    data = _settings(b)
    assert data["email"]["enabled_users"] == 1

    r = b.client.post(
        "/api/admin/notify-settings/email/force", json={"enabled": True},
    )
    assert r.status_code == 200, r.text
    assert r.json()["affected"] == 2
    assert _settings(b)["email"]["enabled_users"] == 2
    rows = b.rows("SELECT notify_email_enabled FROM users WHERE is_bootstrap = 0")
    assert all(bool(row[0]) for row in rows)

    r = b.client.post(
        "/api/admin/notify-settings/email/force", json={"enabled": False},
    )
    assert r.status_code == 200, r.text
    assert r.json()["affected"] == 2
    assert _settings(b)["email"]["enabled_users"] == 0
    rows = b.rows("SELECT notify_email_enabled FROM users WHERE is_bootstrap = 0")
    assert not any(bool(row[0]) for row in rows)

    for student_no, endpoint in [
        (ADMIN_NO, "https://push.example.com/a"),
        (ADMIN_NO, "https://push.example.com/b"),
        (STUDENT_NO, "https://push.example.com/c"),
    ]:
        b.run(
            "INSERT INTO push_subscriptions (student_no, endpoint, p256dh, auth) VALUES (?, ?, ?, ?)",
            student_no, endpoint, "p256dh", "auth",
        )
    browser = _settings(b)["browser"]
    assert browser == {"enabled_users": 2, "subscriptions": 3, "total_users": 2}

    r = b.client.post("/api/admin/notify-settings/webpush/revoke-all")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["affected"] == 3 and body["users"] == 2
    assert b.rows("SELECT COUNT(*) FROM push_subscriptions")[0][0] == 0
    assert _settings(b)["browser"] == {
        "enabled_users": 0, "subscriptions": 0, "total_users": 2,
    }
    logs = b.rows(
        "SELECT detail FROM operation_logs WHERE action = ? ORDER BY id DESC LIMIT 1",
        "吊销全部浏览器通知订阅",
    )
    assert logs and "删除 3 条订阅" in logs[0][0]


def test_user_channel_settings_and_webhook_headers(b):
    # PushPlus：凭据 + 推送成功即已读开关
    assert b.client.get("/api/auth/pushplus").json() == {
        "token": "", "auto_read": False, "available": True,
    }
    assert b.client.put("/api/auth/pushplus", json={"token": "short"}).status_code == 400
    assert b.client.put("/api/auth/pushplus", json={
        "token": "", "auto_read": True,
    }).status_code == 400
    r = b.client.put("/api/auth/pushplus", json={
        "token": "pushplus-token-12345", "auto_read": True,
    })
    assert r.status_code == 200, r.text
    data = b.client.get("/api/auth/pushplus").json()
    assert data["token"] == "pushplus-token-12345" and data["auto_read"] is True
    assert b.rows(
        "SELECT pushplus_token, pushplus_auto_read FROM users WHERE student_no = ?",
        ADMIN_NO,
    )[0] == ("pushplus-token-12345", 1)
    # 旧前端只传 token：保留原有自动已读设置
    r = b.client.put("/api/auth/pushplus", json={"token": "pushplus-token-12345"})
    assert r.status_code == 200 and b.client.get("/api/auth/pushplus").json()["auto_read"] is True
    r = b.client.put("/api/auth/pushplus", json={"token": ""})
    assert r.status_code == 200 and "解除" in r.json()["message"]
    data = b.client.get("/api/auth/pushplus").json()
    assert data["token"] == "" and data["auto_read"] is False
    assert b.rows(
        "SELECT pushplus_auto_read FROM users WHERE student_no = ?", ADMIN_NO,
    )[0][0] == 0

    # Server酱（Turbo）：同样支持推送成功即已读
    assert b.client.get("/api/auth/serverchan").json() == {
        "token": "", "auto_read": False, "available": True,
    }
    assert b.client.put("/api/auth/serverchan", json={"token": "短"}).status_code == 400
    assert b.client.put("/api/auth/serverchan", json={
        "token": "", "auto_read": True,
    }).status_code == 400
    r = b.client.put("/api/auth/serverchan", json={
        "token": "SCT123456Tabcdef", "auto_read": True,
    })
    assert r.status_code == 200, r.text
    data = b.client.get("/api/auth/serverchan").json()
    assert data["token"] == "SCT123456Tabcdef" and data["auto_read"] is True
    r = b.client.put("/api/auth/serverchan", json={"token": "SCT123456Tabcdef"})
    assert r.status_code == 200 and b.client.get("/api/auth/serverchan").json()["auto_read"] is True
    b.client.put("/api/auth/serverchan", json={"token": ""})
    data = b.client.get("/api/auth/serverchan").json()
    assert data["token"] == "" and data["auto_read"] is False

    # Webhook 自定义请求头 + 新占位符
    headers = '{"Authorization": "Bearer abc", "X-Test": "1"}'
    template = '{"who":"{{name}}","qq":"{{qq}}","title":"{{title}}"}'
    r = b.client.put("/api/auth/webhook", json={
        "url": "", "template": "", "headers": headers, "enabled": False,
    })
    assert r.status_code == 200, r.text
    data = b.client.get("/api/auth/webhook").json()
    assert data["headers"] == headers
    assert data["available"] is True
    assert b.rows(
        "SELECT webhook_headers FROM users WHERE student_no = ?", ADMIN_NO,
    )[0][0] == headers

    for bad in [
        '{"Host": "evil.example"}',
        '{"Content-Type": "text/plain"}',
        '{"X-Test": "a\\r\\nb"}',
        '["not", "object"]',
        '{"X-Test": 1}',
    ]:
        r = b.client.put("/api/auth/webhook", json={
            "url": "", "template": "", "headers": bad, "enabled": False,
        })
        assert r.status_code == 400, f"请求头 {bad} 应被拒绝"

    assert b.client.put("/api/auth/webhook", json={
        "url": "", "template": "", "headers": "", "enabled": False,
        "auto_read": True,
    }).status_code == 400, "没填地址不能开启自动已读"

    r = b.client.put("/api/auth/webhook", json={
        "url": "https://1.1.1.1/hook", "template": template,
        "headers": headers, "enabled": True, "auto_read": True,
    })
    assert r.status_code == 200, r.text
    data = b.client.get("/api/auth/webhook").json()
    assert data["url"] == "https://1.1.1.1/hook"
    assert data["enabled"] is True and data["auto_read"] is True
    assert b.rows(
        "SELECT webhook_auto_read FROM users WHERE student_no = ?", ADMIN_NO,
    )[0][0] == 1
    # 旧前端不带 auto_read：保留原有设置
    r = b.client.put("/api/auth/webhook", json={
        "url": "https://1.1.1.1/hook", "template": template,
        "headers": headers, "enabled": True,
    })
    assert r.status_code == 200 and b.client.get("/api/auth/webhook").json()["auto_read"] is True
    # 清空地址会同时关闭自动已读
    r = b.client.put("/api/auth/webhook", json={
        "url": "", "template": template, "headers": headers, "enabled": False,
    })
    assert r.status_code == 200
    data = b.client.get("/api/auth/webhook").json()
    assert data["auto_read"] is False
    assert b.rows(
        "SELECT webhook_auto_read FROM users WHERE student_no = ?", ADMIN_NO,
    )[0][0] == 0
    r = b.client.put("/api/auth/webhook", json={
        "url": "https://1.1.1.1/hook", "template": template,
        "headers": headers, "enabled": True,
    })
    assert r.status_code == 200, r.text

    # 管理员配置域名白名单后，用户保存名单外地址应被拒绝
    r = _save(b, webhook_domains="example.com")
    assert r.status_code == 200, r.text
    r = b.client.put("/api/auth/webhook", json={
        "url": "https://1.1.1.1/hook", "template": template,
        "headers": headers, "enabled": True,
    })
    assert r.status_code == 400
    assert "白名单" in r.json()["detail"]


def test_global_switches_block_test_endpoints(b):
    # 先配置好各渠道的个人凭据（保存接口不受全局开关限制）
    assert b.client.put("/api/auth/bark", json={"bark_key": "device-key-1"}).status_code == 200
    assert b.client.put(
        "/api/auth/pushplus", json={"token": "pushplus-token-12345"},
    ).status_code == 200
    assert b.client.put(
        "/api/auth/serverchan", json={"token": "SCT123456Tabcdef"},
    ).status_code == 200
    assert b.client.put("/api/auth/webhook", json={
        "url": "https://1.1.1.1/hook", "template": "", "headers": "", "enabled": True,
    }).status_code == 200
    assert b.client.put("/api/admin/ops/config", json={"values": {
        "smtp_host": "smtp.example.com", "smtp_port": "465",
        "smtp_security": "ssl", "smtp_user": "oa@example.com",
        "smtp_password": "auth-code",
    }}).status_code == 200

    r = _save(
        b,
        email_enabled=False, bark_enabled=False, webhook_enabled=False,
        pushplus_enabled=False, serverchan_enabled=False,
    )
    assert r.status_code == 200, r.text

    for url, keyword in [
        ("/api/auth/bark/test", "Bark"),
        ("/api/auth/pushplus/test", "PushPlus"),
        ("/api/auth/serverchan/test", "Server酱"),
        ("/api/auth/webhook/test", "Webhook"),
        ("/api/auth/email-notify/test", "邮件通知"),
    ]:
        r = b.client.post(url)
        assert r.status_code == 400, f"{url}: {r.text}"
        assert "管理员已关闭" in r.json()["detail"]
        assert keyword in r.json()["detail"]


def test_weather_force_enable_and_disable(b):
    # 管理员先给自己开启一套个性化配置，之后强制开启不能覆盖它
    r = b.client.put("/api/weather/notify", json={
        "enabled": True,
        "conditions": ["heat"],
        "rain_threshold": 50,
        "heat_threshold": 30,
        "cold_threshold": 5,
        "wind_threshold": 45,
        "window": "today",
        "quiet_start": 1,
        "quiet_end": 2,
    })
    assert r.status_code == 200, r.text
    assert _settings(b)["weather"]["enabled_users"] == 1

    config = {
        "enabled": True,
        "conditions": ["rain", "snow"],
        "rain_threshold": 75,
        "heat_threshold": 38,
        "cold_threshold": -5,
        "wind_threshold": 50,
        "window": "next24h",
        "quiet_start": 23,
        "quiet_end": 6,
    }
    r = b.client.post("/api/admin/notify-settings/weather/force", json=config)
    assert r.status_code == 200, r.text
    assert r.json()["affected"] == 1, "只应开启尚未开启的学生账号"
    assert _settings(b)["weather"]["enabled_users"] == 2

    admin_row = b.rows(
        "SELECT enabled, conditions, rain_threshold, heat_threshold, cold_threshold,"
        " wind_threshold, window, quiet_start, quiet_end FROM weather_notify_settings"
        " WHERE student_no = ?", ADMIN_NO,
    )[0]
    assert bool(admin_row[0]) is True
    assert json_loads(admin_row[1]) == ["heat"]
    assert admin_row[2:] == (50, 30, 5, 45, "today", 1, 2), "已开启账号的配置不能被覆盖"

    student_row = b.rows(
        "SELECT enabled, conditions, rain_threshold, heat_threshold, cold_threshold,"
        " wind_threshold, window, quiet_start, quiet_end FROM weather_notify_settings"
        " WHERE student_no = ?", STUDENT_NO,
    )[0]
    assert bool(student_row[0]) is True
    assert json_loads(student_row[1]) == ["rain", "snow"]
    assert student_row[2:] == (75, 38, -5, 50, "next24h", 23, 6)

    # 再强制开启一次：所有人都已开启，受影响 0，配置保持各自原样
    r = b.client.post("/api/admin/notify-settings/weather/force", json={
        **config, "conditions": ["wind"], "window": "today",
    })
    assert r.status_code == 200, r.text
    assert r.json()["affected"] == 0
    assert b.rows(
        "SELECT conditions, window FROM weather_notify_settings WHERE student_no = ?",
        STUDENT_NO,
    )[0] == ('["rain", "snow"]', "next24h")

    # 条件为空时拒绝开启
    r = b.client.post("/api/admin/notify-settings/weather/force", json={
        **config, "conditions": [],
    })
    assert r.status_code == 400
    assert "天气条件" in r.json()["detail"]

    # 强制关闭所有人的提醒：开关全部关闭，个人配置保留
    r = b.client.post("/api/admin/notify-settings/weather/force", json={"enabled": False})
    assert r.status_code == 200, r.text
    assert r.json()["affected"] == 2
    assert _settings(b)["weather"]["enabled_users"] == 0
    rows = b.rows(
        "SELECT student_no, enabled, conditions, window FROM weather_notify_settings"
        " ORDER BY student_no"
    )
    assert [(no, bool(enabled)) for no, enabled, _, _ in rows] == [
        (ADMIN_NO, False), (STUDENT_NO, False),
    ]
    assert rows[0][2:] == ('["heat"]', "today")
    assert rows[1][2:] == ('["rain", "snow"]', "next24h")

    logs = b.rows(
        "SELECT action FROM operation_logs WHERE action LIKE '%天气提醒%' ORDER BY id"
    )
    assert [row[0] for row in logs] == [
        "强制开启所有人的天气提醒",
        "强制开启所有人的天气提醒",
        "强制关闭所有人的天气提醒",
    ]


def json_loads(text):
    import json
    return json.loads(text)
