"""接口密钥：签发、免登录调用、限速、停用、审计

口径：
· 密钥只对「水印溯源 / 材料校验」两组接口有效，和账号会话完全分开
· 库里只存 sha256，明文只在签发那一刻返回一次
· 每把密钥各自计数，上限全局一个值，后台可改；0 = 不限
· 用密钥调用记在**密钥归属人**头上，detail 里标明是哪把

cd backend && python -m pytest tests/test_api_keys.py -q
"""
import httpx
import pytest

PW = "initpass123"
ADMIN = ("2024000001", "甲", "010001")
COMMITTEE = ("2024000002", "乙", "010002")
STUDENT = ("2024000003", "丙", "010003")

PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< >>\n%%EOF\n"


@pytest.fixture
def b(backend):
    inst = backend(db="api-keys.db", BOOTSTRAP_PASSWORD=PW)
    assert inst.login(password=PW).status_code == 200
    for no, name, tail in (ADMIN, COMMITTEE, STUDENT):
        r = inst.client.post("/api/students", json={
            "student_no": no, "name": name, "id_card": f"11010120060101{tail}",
        })
        assert r.status_code == 200, r.text
    assert inst.client.post(
        "/api/setup/finish", json={"admin_student_no": ADMIN[0]},
    ).status_code == 200
    inst.logout()
    assert inst.login(ADMIN[0], ADMIN[2]).status_code == 200
    # 乙设为班委：用来验「会话也放开到班委」
    assert inst.client.put(
        f"/api/admin/users/{COMMITTEE[0]}/role", json={"role": "committee"},
    ).status_code == 200
    return inst


def as_user(b, who):
    no, _name, tail = who
    c = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    assert c.post("/api/auth/login", json={"student_no": no, "password": tail}).status_code == 200
    return c


def issue_key(b, name="脚本"):
    r = b.client.post("/api/admin/api-keys", json={"name": name})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["raw"].startswith("oa_"), data
    return data["raw"], data["item"]


def call_extract(client, raw=None):
    headers = {"X-API-Key": raw} if raw else {}
    return client.post(
        "/api/admin/file-access-logs/extract",
        headers=headers,
        files={"file": ("x.pdf", PDF, "application/pdf")},
    )


def test_key_works_without_any_login(b):
    """密钥本身就是凭据：不登录、不带 Cookie 也能调"""
    raw, item = issue_key(b, "班委的脚本")

    anon = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    r = call_extract(anon, raw)
    assert r.status_code == 200, r.text
    anon.close()

    # 审计记在密钥归属人（管理员）头上，detail 里带密钥名
    logs = b.rows(
        "select action, detail from operation_logs where action = '调用水印溯源' order by id desc"
    )
    assert logs, "调用没留痕"
    action, detail = logs[0]
    assert "班委的脚本" in (detail or ""), detail


def test_revoked_key_is_rejected(b):
    raw, item = issue_key(b, "待停用")
    assert b.client.delete(f"/api/admin/api-keys/{item['id']}").status_code == 200

    anon = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    r = call_extract(anon, raw)
    assert r.status_code == 401
    anon.close()


def test_bad_key_is_rejected(b):
    anon = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    assert call_extract(anon, "oa_not-a-real-key").status_code == 401
    anon.close()


def test_rate_limit_is_per_key(b):
    """上限按密钥各算各的：改到 2 之后，第三下就 429"""
    raw, _ = issue_key(b, "限速用")
    assert b.client.put("/api/admin/api-keys/rate", json={"rpm_limit": 2}).status_code == 200

    anon = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    assert call_extract(anon, raw).status_code == 200
    assert call_extract(anon, raw).status_code == 200
    third = call_extract(anon, raw)
    assert third.status_code == 429, third.text
    anon.close()

    # 另一把密钥不受这把的计数影响（客户端重建，前一个已经关了）
    other, _ = issue_key(b, "另一把")
    again = httpx.Client(base_url=str(b.client.base_url), timeout=10)
    assert call_extract(again, other).status_code == 200
    again.close()

    # 复原，别影响后面的用例（同一进程共享这个设置）
    assert b.client.put("/api/admin/api-keys/rate", json={"rpm_limit": 60}).status_code == 200


def test_committee_session_is_enough(b):
    """班委的浏览器会话也能用（本轮放开的就是这一档）"""
    c = as_user(b, COMMITTEE)
    r = call_extract(c)
    assert r.status_code == 200, r.text
    c.close()


def test_student_session_is_forbidden(b):
    c = as_user(b, STUDENT)
    r = call_extract(c)
    assert r.status_code == 403, r.text
    c.close()


def test_key_management_needs_admin(b):
    c = as_user(b, COMMITTEE)
    assert c.get("/api/admin/api-keys").status_code == 403
    assert c.post("/api/admin/api-keys", json={"name": "x"}).status_code == 403
    c.close()


def test_key_list_never_returns_the_secret(b):
    issue_key(b, "查列表")
    data = b.client.get("/api/admin/api-keys").json()
    assert data["rpm_limit"] >= 0
    for item in data["items"]:
        assert "raw" not in item and "key_hash" not in item
        assert item["prefix"].startswith("oa_")
