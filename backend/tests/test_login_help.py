"""登录页两个说明弹窗：固定说明由系统写死，管理员只补「找谁」

    cd backend && python -m pytest tests/test_login_help.py -q

口径：
  - 固定说明不吃管理员配置：不支持自助找回、封禁原因与解封时间都是系统算的；
  - 管理员补的 Markdown 原样下发，没配就是空串（前端据此决定显示不显示）；
  - 封禁文案必须带 IP 与解封时间 —— 用户要能确认「封的是不是我这台」。
"""

import pytest

PW = "initpass123"
ADMIN = "2024000001"


@pytest.fixture
def world(backend):
    b = backend(db="login_help.db", BOOTSTRAP_PASSWORD=PW)
    assert b.login(password=PW).status_code == 200
    r = b.client.post("/api/students", json={
        "student_no": ADMIN, "name": "甲", "id_card": "110101200601010001",
    })
    assert r.status_code < 300, r.text
    assert b.client.post(
        "/api/setup/finish", json={"admin_student_no": ADMIN}
    ).status_code < 300
    # 初始化完成后临时账号就删了，得用真管理员重新登录
    b.logout()
    assert b.login(student_no=ADMIN, password="010001").status_code == 200
    return b


def test_help_fields_default_to_empty(world):
    """没配时是空串：前端不必猜「null 该怎么办」"""
    body = world.client.get("/api/auth/captcha-required").json()
    assert body["password_help"] == ""
    assert body["ban_help"] == ""


def test_admin_markdown_is_passed_through(world):
    b = world
    r = b.client.put("/api/admin/ops/config", json={"values": {
        "password_help_markdown": "联系班长：张三\n\n- 工作时间外请留言",
        "login_ban_help_markdown": "在宿舍路由器上换个网络再试",
    }})
    assert r.status_code == 200, r.text

    body = b.client.get("/api/auth/captcha-required").json()
    assert "联系班长" in body["password_help"]
    assert "换个网络" in body["ban_help"]


def test_ban_message_carries_ip_and_expiry(world):
    """封禁文案：带 IP、带解封时间

    直接测措辞函数。真封禁要先过 is_ban_candidate（回环地址会被排除，
    测试环境里打不出来），那条判定另有测试覆盖，不在这里重复。
    """
    from datetime import datetime
    from types import SimpleNamespace

    from app.api.auth import _ban_detail

    until = datetime(2026, 12, 11, 20, 30)
    msg = _ban_detail(SimpleNamespace(expires_at=until), "203.0.113.7")
    assert "203.0.113.7" in msg, "要写出是哪个 IP，用户才能确认封的是不是自己"
    assert "登录失败次数过多" in msg
    assert "将在 2026-12-11 20:30 后解封" in msg
    assert "请联系管理员" in msg

    # 永久封禁没有解封时间，那半句不能空着说「将在 后解封」
    forever = _ban_detail(SimpleNamespace(expires_at=None), "203.0.113.7")
    assert "永久封禁" in forever
    assert "将在" not in forever
    assert "请联系管理员" in forever
