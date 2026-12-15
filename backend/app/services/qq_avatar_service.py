"""仅为当前用户解析 QQ 头像；内存缓存、合并并发，外部服务故障不影响登录。"""
import hashlib
import io
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, TimeoutError

import requests
from PIL import Image

ORIGIN = "https://gravatar.cdn.xzzo.cn"
MAX_BYTES = 256 * 1024
# 镜像在海外访问时偶发慢响应（实测首包 3 秒以上），原先 2 秒读超时会误判失败并缓存 5 分钟 404；
# 放宽到 connect 3s / read 6s，仍远短于页面等待上限。
REQUEST_TIMEOUT = (3, 6)
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="qq-avatar")
_lock = threading.Lock()
_cache = OrderedDict()
_pending = {}
_placeholder = None
_placeholder_lock = threading.Lock()


def normalize_qq(value: str | None) -> str | None:
    value = (value or "").strip()
    return value if re.fullmatch(r"[1-9][0-9]{4,14}", value) else None


def avatar_hash(qq: str) -> str:
    return hashlib.sha256(qq.encode("utf-8")).hexdigest()


def _download(session, path):
    # 目标只能是固定服务地址。禁止跟随重定向，限制响应体，避免头像成为任意代理。
    with session.get(ORIGIN + path, timeout=REQUEST_TIMEOUT, allow_redirects=False, stream=True) as response:
        response.raise_for_status()
        if not response.headers.get("Content-Type", "").startswith("image/"):
            raise ValueError("头像服务未返回图片")
        data = bytearray()
        for chunk in response.iter_content(8192):
            data.extend(chunk)
            if len(data) > MAX_BYTES:
                raise ValueError("头像超过大小限制")
    with Image.open(io.BytesIO(data)) as image:
        if image.format not in ("JPEG", "PNG", "WEBP") or max(image.size) > 1024:
            raise ValueError("不支持的头像格式")
        media_type = Image.MIME[image.format]
        image.verify()
    return bytes(data), media_type


def _default_digest(session):
    global _placeholder
    with _placeholder_lock:
        if _placeholder and _placeholder[0] > time.monotonic():
            return _placeholder[1]
        data, _ = _download(session, "/qq/")
        digest = hashlib.sha256(data).digest()
        _placeholder = (time.monotonic() + 3600, digest)
        return digest


def _resolve(qq):
    try:
        with requests.Session() as session:
            session.headers["User-Agent"] = "class-oa/qq-avatar"
            # 官方生成工具也需要此步骤：SHA-256 无法直接反推出 QQ 号。
            with session.get(
                ORIGIN + "/qq/index.php", params={"action": "generate", "qq": qq},
                timeout=REQUEST_TIMEOUT, allow_redirects=False,
            ) as response:
                response.raise_for_status()
                if not response.json().get("success"):
                    return None
            default = _default_digest(session)
            avatar = _download(session, f"/qq/{avatar_hash(qq)}?s=160")
            # 未登记、失效的 hash 也可能返回 200 默认图，不能只看 HTTP 状态。
            if hashlib.sha256(avatar[0]).digest() == default:
                return None
            return avatar
    except Exception:
        return None


def _load(qq):
    result = _resolve(qq)
    with _lock:
        _cache[qq] = (time.monotonic() + (3600 if result else 300), result)
        _cache.move_to_end(qq)
        while len(_cache) > 128:
            _cache.popitem(last=False)
    return result


def _forget(qq):
    with _lock:
        _pending.pop(qq, None)


def prefetch_avatar(qq):
    """只启动后台任务，组装登录信息时不等待第三方网络。"""
    qq = normalize_qq(qq)
    if not qq:
        return None
    with _lock:
        saved = _cache.get(qq)
        if saved and saved[0] > time.monotonic():
            return None
        if qq in _pending:
            return _pending[qq]
        if len(_pending) >= 64:
            return None
        future = _pool.submit(_load, qq)
        _pending[qq] = future
    future.add_done_callback(lambda _: _forget(qq))
    return future


def get_avatar(qq):
    qq = normalize_qq(qq)
    if not qq:
        return None
    future = prefetch_avatar(qq)
    if future:
        try:
            return future.result(timeout=8)
        except TimeoutError:
            return None
    with _lock:
        saved = _cache.get(qq)
        return saved[1] if saved and saved[0] > time.monotonic() else None
