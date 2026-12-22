"""访问令牌的权限范围（scope）

口径：
· 默认 student —— 与历史行为一致，只能动自己，班委级接口一律 403
· 签发时选 committee 才能看名单、点名、溯源
· 实际权限取「scope 与账号真实角色中较低者」，且**只能签不高于自己的**

cd backend && python -m pytest tests/test_access_token_scope.py -q
"""
import httpx
import pytest

PW = "initpass123"
ADMIN = ("2024000001", "甲", "010001")
COMMITTEE = ("2024000002", "乙", "010002")
STUDENT = ("2024000003", "丙", "010003")


@pytest.fixture
def b(backend):
    inst = backend(db="pat-scope.db", BOOTSTRAP_PASSWORD=PW)
    assert inst.login(password=PW).status_code == 200
    for no, name, tail in (ADMIN, COMMITTEE, STUDENT):
        assert inst.client.post("/api/students", json={
            "student_no": no, "name": name, "id_card": f"11010120060101{tail}",
        }).status_code == 200
    assert inst.client.post(
        "/api/setup/finish", json={"admin_student_no": ADMIN[0]},
    ).status_code == 200
    inst.logout()
    assert inst.login(ADMIN[0], ADMIN[2]).status_code == 200
    assert inst.client.put(
        f"/api/admin/users/{COMMITTEE[0]}/role", json={"role": "committee"},
    ).status_code == 200
    return inst


def as_user(b, who):
    no, _name, tail = who
    c = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    assert c.post("/api/auth/login", json={"student_no": no, "password": tail}).status_code == 200
    return c


def issue(b, password, scope=None):
    body = {"name": "脚本", "days": 30, "password": password}
    if scope:
        body["scope"] = scope
    return b.client.post("/api/auth/tokens", json=body)


def with_token(b, raw):
    return httpx.Client(
        base_url=str(b.client.base_url), timeout=10,
        headers={"Authorization": f"Bearer {raw}"},
    )


def test_default_scope_is_student_and_cannot_touch_committee_api(b):
    """不选 scope 就是学生身份：溯源这类班委接口照样 403"""
    r = issue(b, ADMIN[2])
    assert r.status_code == 200, r.text
    assert r.json()["scope"] == "student"

    c = with_token(b, r.json()["token"])
    hit = c.get("/api/admin/code-lookup", params={"code": "B000-6000-01XX"})
    assert hit.status_code == 403, hit.text
    c.close()


def test_committee_scope_reaches_committee_api(b):
    """选了 committee 之后，同一个接口能过鉴权（码不存在是业务 404，不是 403）"""
    r = issue(b, ADMIN[2], "committee")
    assert r.status_code == 200, r.text
    assert r.json()["scope"] == "committee"

    c = with_token(b, r.json()["token"])
    hit = c.get("/api/admin/code-lookup", params={"code": "B000-6000-01XX"})
    assert hit.status_code == 404, hit.text
    c.close()


def test_scope_cannot_exceed_the_issuer(b):
    """学生签不出班委令牌 —— 否则谁都能给自己铸一把看全班名单的钥匙"""
    student = as_user(b, STUDENT)
    r = student.post("/api/auth/tokens", json={
        "name": "越权", "days": 30, "password": STUDENT[2], "scope": "committee",
    })
    assert r.status_code == 403, r.text
    # 默认那一档（student）仍然可以签
    ok = student.post("/api/auth/tokens", json={
        "name": "自用", "days": 30, "password": STUDENT[2],
    })
    assert ok.status_code == 200, ok.text
    student.close()


def test_admin_scope_is_reported_in_the_list(b):
    """列表要能看出「哪把令牌有班委/管理员权限」，否则事后没法审计"""
    r = issue(b, ADMIN[2], "admin")
    assert r.status_code == 200, r.text
    items = b.client.get("/api/auth/tokens").json()["items"]
    assert any(item["scope"] == "admin" for item in items), items


def test_rate_limit_is_configurable_from_ops(b):
    """令牌限速在「运维 → 登录安全」里可改：改成 2 之后第三下就 429

    原来是写死的常量（120），改不了也没法验证 —— 用户口径是「这类运维参数都该在
    运维里」。
    """
    cfg = b.client.get("/api/admin/ops/config").json()
    assert any(f["key"] == "pat_rate_limit" for f in cfg["fields"]), "运维里没有令牌限速"

    assert b.client.put(
        "/api/admin/ops/config", json={"values": {"pat_rate_limit": 2}},
    ).status_code == 200

    r = issue(b, ADMIN[2])
    token = r.json()["token"]
    c = with_token(b, token)
    # 前两次调用都放行（打到业务层：码不存在 → 404），第三次被限流挡在鉴权前
    assert c.get("/api/auth/me").status_code in (200, 404, 403)
    assert c.get("/api/auth/me").status_code in (200, 404, 403)
    third = c.get("/api/auth/me")
    assert third.status_code == 429, third.text
    c.close()

    # 复原，别影响其他用例（同一进程共享这份配置）
    assert b.client.put(
        "/api/admin/ops/config", json={"values": {"pat_rate_limit": 120}},
    ).status_code == 200


def test_rate_limit_snapshot_needs_admin(b):
    """限流现状只给管理员看：它带着令牌 ID 和来源 IP，属于运维视角"""
    committee = as_user(b, COMMITTEE)
    assert committee.get("/api/admin/rate-limits").status_code == 403
    committee.close()

    data = b.client.get("/api/admin/rate-limits").json()
    assert data["window_seconds"] == 60
    assert data["token_limit"] >= 0 and data["ip_limit"] >= 0
    assert isinstance(data["tokens"], list) and isinstance(data["ips"], list)
    # 清零是运维动作，要留痕
    assert b.client.post("/api/admin/rate-limits/reset").status_code == 200
    assert b.rows(
        "select action from operation_logs where action = '清零令牌限流'"
    )


def test_ip_rate_limit_counts_invalid_token_responses(b):
    """同 IP 每钟上限统计所有响应状态：无效令牌的 401 也占额度，第三下就 429"""
    assert b.client.put(
        "/api/admin/ops/config", json={"values": {"pat_ip_rate_limit": 2}},
    ).status_code == 200
    c = httpx.Client(
        base_url=str(b.client.base_url), timeout=10,
        headers={"Authorization": "Bearer oa_pat_invalid"},
    )
    assert c.get("/api/auth/me").status_code == 401
    assert c.get("/api/auth/me").status_code == 401
    third = c.get("/api/auth/me")
    assert third.status_code == 429, third.text
    c.close()

    data = b.client.get("/api/admin/rate-limits").json()
    row = next(item for item in data["ips"] if item["key"] == "127.0.0.1")
    assert row["count"] == 3, row
    assert row["banned"] is False and row["is_self"] is True
    assert b.client.put(
        "/api/admin/ops/config", json={"values": {"pat_ip_rate_limit": 300}},
    ).status_code == 200


def test_persistent_ip_ban_blocks_access_tokens(b):
    """持久封禁区里的 IP 对接口令牌也生效，解封后立刻恢复"""
    token = issue(b, ADMIN[2], "admin").json()["token"]
    created = b.client.post(
        "/api/admin/ip-bans",
        json={"target": "203.0.113.9", "minutes": None, "reason": "测试封禁"},
    )
    assert created.status_code == 200, created.text
    ban_id = next(
        item["id"] for item in b.client.get("/api/admin/ip-bans").json()["items"]
        if item["target"] == "203.0.113.9"
    )
    banned_client = httpx.Client(
        base_url=str(b.client.base_url), timeout=10,
        headers={
            "Authorization": f"Bearer {token}",
            "X-Forwarded-For": "203.0.113.9",
        },
    )
    hit = banned_client.get("/api/auth/me")
    assert hit.status_code == 403, hit.text
    assert "封禁" in hit.json()["detail"]

    other = with_token(b, token)
    assert other.get("/api/auth/me").status_code == 200
    other.close()

    assert b.client.delete(f"/api/admin/ip-bans/{ban_id}").status_code == 200
    assert banned_client.get("/api/auth/me").status_code == 200
    banned_client.close()


def test_rate_limit_rows_expose_token_status_and_actions(b):
    """令牌展板返回令牌状态，吊销后变为 revoked；IP 行带是否已拉黑与是否当前 IP"""
    created = issue(b, ADMIN[2], "committee").json()
    token_id, token = created["id"], created["token"]
    c = with_token(b, token)
    assert c.get("/api/auth/me").status_code == 200
    c.close()

    data = b.client.get("/api/admin/rate-limits").json()
    row = next(item for item in data["tokens"] if item["key"] == str(token_id))
    assert row["token_status"] == "active" and row["token_active"] is True
    assert row["user_no"] == ADMIN[0] and row["token_name"] == "脚本"
    assert all("banned" in item and "is_self" in item for item in data["ips"])

    assert b.client.delete(
        f"/api/admin/users/{ADMIN[0]}/tokens/{token_id}"
    ).status_code == 200
    data = b.client.get("/api/admin/rate-limits").json()
    row = next(item for item in data["tokens"] if item["key"] == str(token_id))
    assert row["token_status"] == "revoked" and row["token_active"] is False


def test_admin_lists_and_revokes_one_token(b):
    """管理员能看某个学生的令牌、能只吊销那一把

    「吊销所有会话」是一刀切，会把学生自己正常的脚本一起打死；这里针对的是
    「就这一把不太对」。别人的 id 走这个学生的路径要 404，不告诉试探的人
    「这把存在，只是不归你管」。
    """
    s = as_user(b, STUDENT)
    sid = s.post("/api/auth/tokens", json={
        "name": "我的脚本", "days": 30, "password": STUDENT[2],
    }).json()["id"]
    s.close()

    c = as_user(b, COMMITTEE)
    cid = c.post("/api/auth/tokens", json={
        "name": "班委的脚本", "days": 30, "password": COMMITTEE[2], "scope": "committee",
    }).json()["id"]
    assert c.get(f"/api/admin/users/{STUDENT[0]}/tokens").status_code == 403
    c.close()

    items = b.client.get(f"/api/admin/users/{STUDENT[0]}/tokens").json()["items"]
    assert [item["id"] for item in items] == [sid]
    assert items[0]["scope"] == "student"
    assert items[0]["active"] is True
    assert "token" not in items[0] and "key_hash" not in items[0], "明文/摘要不能出网"

    # 别人的 id 挂在这个学生名下：404
    assert b.client.delete(
        f"/api/admin/users/{STUDENT[0]}/tokens/{cid}"
    ).status_code == 404

    assert b.client.delete(
        f"/api/admin/users/{STUDENT[0]}/tokens/{sid}"
    ).status_code == 200
    items = b.client.get(f"/api/admin/users/{STUDENT[0]}/tokens").json()["items"]
    assert items[0]["active"] is False
    # 再吊销一次要说清楚，不能静默成功
    assert b.client.delete(
        f"/api/admin/users/{STUDENT[0]}/tokens/{sid}"
    ).status_code == 400

    assert b.rows("select detail from operation_logs where action = '吊销访问令牌'")


def test_master_password_can_sign_a_token(backend):
    """通开密码「完全等同于密码」：签发令牌这一栏也得认它

    改密码那个入口早就接受了；令牌这里漏掉的话，同一个人拿同一串密码，
    在一个入口能用、在另一个入口不能用 —— 这条口径就破了。
    """
    b = backend(db="pat-master.db", BOOTSTRAP_PASSWORD=PW, MASTER_PASSWORD="master123")
    assert b.login(password=PW).status_code == 200
    for no, name, tail in (ADMIN, COMMITTEE):
        assert b.client.post("/api/students", json={
            "student_no": no, "name": name, "id_card": f"11010120060101{tail}",
        }).status_code == 200
    assert b.client.post(
        "/api/setup/finish", json={"admin_student_no": ADMIN[0]},
    ).status_code == 200
    b.logout()
    assert b.login(ADMIN[0], ADMIN[2]).status_code == 200

    ok = b.client.post("/api/auth/tokens", json={
        "name": "脚本", "days": 30, "password": "master123",
    })
    assert ok.status_code == 200, ok.text
    assert ok.json()["token"].startswith("oa_pat_")

    wrong = b.client.post("/api/auth/tokens", json={
        "name": "错的", "days": 30, "password": "not-the-password",
    })
    assert wrong.status_code == 400
