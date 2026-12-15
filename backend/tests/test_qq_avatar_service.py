"""定向测试：不连接头像服务，不读取业务数据库。"""
import hashlib
import threading

import pytest

from app.services import qq_avatar_service as service


@pytest.fixture(autouse=True)
def temp_avatar_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "QQ_AVATAR_DIR", tmp_path / "qq_avatars")
    monkeypatch.setattr(service, "_pending", set())
    yield


def test_normalize_and_hash():
    assert service.normalize_qq(" 123456789 ") == "123456789"
    for value in (None, "", "123", "0123456", "https://example.com", "12345@qq.com"):
        assert service.normalize_qq(value) is None
    assert service.avatar_hash("123456789") == hashlib.sha256(b"123456789").hexdigest()


def test_fetch_now_saves_cache_and_cached_reads_it(monkeypatch):
    calls = []

    def fake(qq):
        calls.append(qq)
        return b"image-bytes", "image/jpeg"

    monkeypatch.setattr(service, "download", fake)
    assert service.cached("123456789") is None
    assert service.fetch_now("123456789") is True
    assert calls == ["123456789"]
    assert service.cached("123456789") == (b"image-bytes", "image/jpeg")
    assert service.version("123456789")


def test_fetch_now_failure_does_not_cache(monkeypatch):
    monkeypatch.setattr(service, "download", lambda qq: (_ for _ in ()).throw(RuntimeError("timeout")))
    assert service.fetch_now("123456789") is False
    assert service.cached("123456789") is None
    assert service.version("123456789") is None


def test_retry_exhausts_and_calls_callback(monkeypatch):
    calls = []
    done = threading.Event()
    exhausted = []

    def fake(qq):
        calls.append(qq)
        raise RuntimeError("timeout")

    monkeypatch.setattr(service, "download", fake)
    # 用户操作那一次同步尝试 + 后台 retry 里的 ATTEMPTS-1 次 = 总共最多 ATTEMPTS 次
    assert service.fetch_now("123456789") is False
    thread = service.retry_in_background(
        "123456789", on_exhausted=lambda: (exhausted.append(True), done.set()), delays=(0, 0, 0, 0)
    )
    assert thread is not None
    assert done.wait(2)
    thread.join(1)
    assert len(calls) == service.ATTEMPTS
    assert exhausted == [True]


def test_retry_stops_after_success(monkeypatch):
    calls = []

    def fake(qq):
        calls.append(qq)
        if len(calls) >= 2:
            return b"image-bytes", "image/jpeg"
        raise RuntimeError("timeout")

    monkeypatch.setattr(service, "download", fake)
    done = threading.Event()
    exhausted = []

    def on_exhausted():
        exhausted.append(True)
        done.set()

    thread = service.retry_in_background("123456789", on_exhausted=on_exhausted, delays=(0, 0, 0, 0))
    thread.join(2)
    assert service.cached("123456789") == (b"image-bytes", "image/jpeg")
    assert exhausted == [], "成功后不能关掉用户开关"


def test_route_never_uses_a_target_qq_from_the_request(monkeypatch):
    from types import SimpleNamespace
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api import auth

    app = FastAPI()
    app.include_router(auth.router)
    user = SimpleNamespace(student_no="current", is_external=False, qq_avatar_enabled=True)
    app.dependency_overrides[auth.get_current_user] = lambda: user
    app.dependency_overrides[auth.get_db] = lambda: None
    seen = []
    monkeypatch.setattr(auth, "_student_of", lambda db, current: SimpleNamespace(qq="123456789", email=""))
    monkeypatch.setattr(service, "cached", lambda qq: seen.append(qq) or (b"image", "image/jpeg"))
    with TestClient(app) as client:
        response = client.get("/api/auth/qq-avatar?qq=987654321&u=current")
        assert response.status_code == 200
        assert seen == ["123456789"]
        assert response.headers["cache-control"] == "private, max-age=600"
        # u 与当前会话账号不符（旧标签页的地址）：直接 404，不把当前账号的头像喂给旧地址
        assert client.get("/api/auth/qq-avatar?u=other").status_code == 404
        assert seen == ["123456789"]
        # 开关关闭时即使有缓存也 404
        user.qq_avatar_enabled = False
        assert client.get("/api/auth/qq-avatar?u=current").status_code == 404
        user.is_external = True
        user.qq_avatar_enabled = True
        assert client.get("/api/auth/qq-avatar").status_code == 404


def test_setting_rejects_enable_without_qq(monkeypatch):
    from types import SimpleNamespace
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api import auth

    app = FastAPI()
    app.include_router(auth.router)
    user = SimpleNamespace(student_no="current", is_external=False, qq_avatar_enabled=False)
    app.dependency_overrides[auth.get_current_user] = lambda: user
    app.dependency_overrides[auth.get_db] = lambda: SimpleNamespace(commit=lambda: None)
    monkeypatch.setattr(auth, "_student_of", lambda db, current: SimpleNamespace(qq=""))
    with TestClient(app) as client:
        r = client.put("/api/auth/qq-avatar-setting", json={"enabled": True})
        assert r.status_code == 400
        assert "QQ" in r.json()["detail"]
        # 关闭是幂等的，不需要 QQ
        r = client.put("/api/auth/qq-avatar-setting", json={"enabled": False})
        assert r.status_code == 200
        assert user.qq_avatar_enabled is False


def test_setting_enable_fetches_once_and_refresh_uses_cache(monkeypatch):
    from types import SimpleNamespace
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api import auth

    fetched = []
    monkeypatch.setattr(service, "download", lambda qq: fetched.append(qq) or (b"img", "image/jpeg"))
    app = FastAPI()
    app.include_router(auth.router)
    user = SimpleNamespace(student_no="current", is_external=False, qq_avatar_enabled=False)
    app.dependency_overrides[auth.get_current_user] = lambda: user
    app.dependency_overrides[auth.get_db] = lambda: SimpleNamespace(commit=lambda: None)
    monkeypatch.setattr(auth, "_student_of", lambda db, current: SimpleNamespace(qq="123456789"))
    with TestClient(app) as client:
        r = client.put("/api/auth/qq-avatar-setting", json={"enabled": True})
        assert r.status_code == 200 and "已开启" in r.json()["message"]
        assert user.qq_avatar_enabled is True
        assert fetched == ["123456789"]
        r = client.post("/api/auth/qq-avatar/refresh")
        assert r.status_code == 200
        assert fetched == ["123456789", "123456789"]
        assert service.cached("123456789") == (b"img", "image/jpeg")


def test_setting_enable_failure_schedules_retry_and_refresh_requires_enabled(monkeypatch):
    from types import SimpleNamespace
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api import auth

    scheduled = []
    monkeypatch.setattr(service, "fetch_now", lambda qq: False)
    monkeypatch.setattr(auth, "_schedule_qq_retry", lambda student_no, qq: scheduled.append((student_no, qq)))
    app = FastAPI()
    app.include_router(auth.router)
    user = SimpleNamespace(student_no="current", is_external=False, qq_avatar_enabled=False)
    app.dependency_overrides[auth.get_current_user] = lambda: user
    app.dependency_overrides[auth.get_db] = lambda: SimpleNamespace(commit=lambda: None)
    monkeypatch.setattr(auth, "_student_of", lambda db, current: SimpleNamespace(qq="123456789"))
    with TestClient(app) as client:
        # 没开启时刷新会被拒绝
        assert client.post("/api/auth/qq-avatar/refresh").status_code == 400
        r = client.put("/api/auth/qq-avatar-setting", json={"enabled": True})
        assert r.status_code == 200
        assert scheduled == [("current", "123456789")], "开启失败要安排后台重试"
