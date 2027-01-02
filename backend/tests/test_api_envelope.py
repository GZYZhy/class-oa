"""所有 /api JSON 响应的统一外层字段

    cd backend && python -m pytest tests/test_api_envelope.py -q
"""

import httpx
import pytest

PW = "initpass123"
ADMIN_NO = "2024000001"


@pytest.fixture
def b(backend):
    inst = backend(
        db="api-envelope.db",
        BOOTSTRAP_PASSWORD=PW,
        SITE_NAME="测试站点",
    )
    assert inst.login(password=PW).status_code == 200
    r = inst.client.post("/api/students", json={
        "student_no": ADMIN_NO, "name": "管理员",
        "id_card": "110101200601010001",
    })
    assert r.status_code == 200, r.text
    assert inst.client.post(
        "/api/setup/finish", json={"admin_student_no": ADMIN_NO},
    ).status_code == 200
    inst.logout()
    assert inst.login(ADMIN_NO, "010001").status_code == 200
    return inst


def _raw(b):
    client = httpx.Client(base_url=b.base_url, cookies=b.client.cookies)
    client.unwrap_legacy = False
    return client


def _assert_meta(data, status_code, status_ok=True):
    assert data["statusOK"] is status_ok
    assert data["httpCode"] == status_code
    assert isinstance(data["respondTimestamp"], int)
    assert abs(data["respondTimestamp"] - int(__import__("time").time())) <= 10
    if status_ok:
        assert data["serverInfo"]["siteName"] == "测试站点"
        assert data["serverInfo"]["serverVersion"]
        assert data["serverInfo"]["serverStatus"] == "OK"
    else:
        assert "serverInfo" not in data, "非 2xx 响应不应携带 serverInfo"


def test_object_response_gets_metadata_merged_at_top_level(b):
    raw = _raw(b)
    try:
        r = raw.get("/api/health")
        assert r.status_code == 200
        data = r.json()
        _assert_meta(data, 200)
        # 原有业务字段仍在顶层，兼容旧调用方
        assert data["status"] == "ok"
        assert data["version"] == data["serverInfo"]["serverVersion"]
    finally:
        raw.close()


def test_array_response_is_wrapped_under_data(b):
    raw = _raw(b)
    try:
        r = raw.get("/api/notices")
        assert r.status_code == 200, r.text
        data = r.json()
        _assert_meta(data, 200)
        assert set(data.keys()) == {
            "statusOK", "httpCode", "serverInfo", "respondTimestamp", "data",
        }
        assert isinstance(data["data"], list)
    finally:
        raw.close()


def test_error_response_carries_metadata_and_keeps_detail(b):
    raw = httpx.Client(base_url=b.base_url)
    raw.unwrap_legacy = False
    try:
        r = raw.get("/api/auth/me")
        assert r.status_code == 401
        data = r.json()
        _assert_meta(data, 401, status_ok=False)
        assert isinstance(data["detail"], str) and data["detail"]
    finally:
        raw.close()


def test_non_json_response_is_left_untouched(b):
    raw = _raw(b)
    try:
        r = raw.get("/api/auth/captcha")
        assert r.status_code == 200
        assert r.content.startswith(b"\x89PNG")
        assert "statusOK" not in r.content[:100].decode("latin-1", errors="ignore")
    finally:
        raw.close()


def test_validation_error_also_carries_metadata(b):
    raw = _raw(b)
    try:
        # 空 body 提交登录（缺少必填字段）→ 422，detail 是数组
        r = raw.post("/api/auth/login", json={})
        assert r.status_code == 422
        data = r.json()
        _assert_meta(data, 422, status_ok=False)
        assert isinstance(data["detail"], list)
    finally:
        raw.close()


def test_server_status_values_are_extensible():
    """serverStatus 当前为 OK，并预留降级 / 维护 / 停机三种状态取值"""
    from app import middleware

    assert middleware.current_server_status() == "OK"
    assert set(middleware.SERVER_STATUS_LABELS) == {
        "OK", "DEGRADED", "MAINTENANCE", "DOWN",
    }
    assert middleware.SERVER_STATUS_LABELS["OK"] == "正常"
    assert middleware.SERVER_STATUS_LABELS["DEGRADED"] == "降级"
    assert middleware.SERVER_STATUS_LABELS["MAINTENANCE"] == "维护"
    assert middleware.SERVER_STATUS_LABELS["DOWN"] == "停机"
