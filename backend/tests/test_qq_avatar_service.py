"""定向测试：不连接头像服务，不读取业务数据库。"""
import hashlib
import threading

import pytest

from app.services import qq_avatar_service as service


@pytest.fixture(autouse=True)
def clear_cache():
    service._cache.clear()
    yield
    service._cache.clear()


def test_normalize_and_hash():
    assert service.normalize_qq(" 123456789 ") == "123456789"
    for value in (None, "", "123", "0123456", "https://example.com", "12345@qq.com"):
        assert service.normalize_qq(value) is None
    assert service.avatar_hash("123456789") == hashlib.sha256(b"123456789").hexdigest()


def test_cache_and_merge_concurrent_requests(monkeypatch):
    entered = threading.Event()
    release = threading.Event()
    calls = []
    image = (b"image", "image/jpeg")

    def resolve(qq):
        calls.append(qq)
        entered.set()
        assert release.wait(2)
        return image

    monkeypatch.setattr(service, "_resolve", resolve)
    first = service.prefetch_avatar("123456789")
    try:
        assert entered.wait(2)
        assert service.prefetch_avatar("123456789") is first
    finally:
        release.set()
    assert first.result(timeout=2) == image
    assert service.get_avatar("123456789") == image
    assert calls == ["123456789"]


def test_failure_is_cached_and_invalid_qq_never_requests(monkeypatch):
    calls = []
    monkeypatch.setattr(service, "_resolve", lambda qq: calls.append(qq))
    assert service.get_avatar("123456789") is None
    assert service.get_avatar("123456789") is None
    assert service.get_avatar("https://localhost/") is None
    assert calls == ["123456789"]


def test_200_placeholder_is_not_a_valid_avatar(monkeypatch):
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def raise_for_status(self): pass
        def json(self): return {"success": True}

    class Session(Response):
        headers = {}
        def get(self, *args, **kwargs): return Response()

    monkeypatch.setattr(service.requests, "Session", Session)
    monkeypatch.setattr(service, "_default_digest", lambda _: hashlib.sha256(b"placeholder").digest())
    monkeypatch.setattr(service, "_download", lambda *args: (b"placeholder", "image/jpeg"))
    assert service._resolve("123456789") is None
    monkeypatch.setattr(service, "_download", lambda *args: (b"real-avatar", "image/jpeg"))
    assert service._resolve("123456789") == (b"real-avatar", "image/jpeg")


def test_route_never_uses_a_target_qq_from_the_request(monkeypatch):
    from types import SimpleNamespace
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api import auth

    app = FastAPI()
    app.include_router(auth.router)
    user = SimpleNamespace(student_no="current", is_external=False)
    app.dependency_overrides[auth.get_current_user] = lambda: user
    app.dependency_overrides[auth.get_db] = lambda: None
    seen = []
    monkeypatch.setattr(auth, "_student_of", lambda db, current: SimpleNamespace(qq="123456789"))
    monkeypatch.setattr(service, "get_avatar", lambda qq: seen.append(qq) or (b"image", "image/jpeg"))
    with TestClient(app) as client:
        response = client.get("/api/auth/qq-avatar?qq=987654321&u=current")
        assert response.status_code == 200
        assert seen == ["123456789"]
        assert response.headers["cache-control"] == "private, max-age=600"
        # u 与当前会话账号不符（旧标签页的地址）：直接 404，不把当前账号的头像喂给旧地址
        assert client.get("/api/auth/qq-avatar?u=other").status_code == 404
        assert seen == ["123456789"]
        user.is_external = True
        monkeypatch.setattr(service, "get_avatar", lambda qq: seen.append(qq))
        assert client.get("/api/auth/qq-avatar").status_code == 404
        assert seen[-1] is None
