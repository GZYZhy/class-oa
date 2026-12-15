"""QQ 镜像头像：只在用户主动开启开关或点击刷新时拉取一次，拉到的图片缓存到磁盘。

默认（未开启开关）完全不访问镜像服务，顶栏使用个人档案照片。
开启后「拉到什么用什么」：不再辨认镜像返回的默认占位图，连不上时最多重试 5 次
（含用户操作时那次同步尝试），仍失败则由调用方静默关闭开关。
"""
import hashlib
import io
import os
import re
import threading
import time
from pathlib import Path

import requests
from PIL import Image

from ..config import BASE_DIR

ORIGIN = "https://gravatar.cdn.xzzo.cn"
MAX_BYTES = 256 * 1024
REQUEST_TIMEOUT = (3, 6)
# 连不上镜像时最多尝试的次数（含用户操作那一次同步尝试）
ATTEMPTS = 5
# 首次失败后后台重试的间隔（秒），长度 = ATTEMPTS - 1
RETRY_DELAYS = (1, 2, 4, 8)

# 缓存目录：与其它数据目录一样可用环境变量换走（测试用）
QQ_AVATAR_DIR = Path(os.environ.get("QQ_AVATAR_DIR") or (BASE_DIR / "data" / "qq_avatars"))
_MEDIA = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
_EXT_OF_MEDIA = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}

_lock = threading.Lock()
_pending = set()


def normalize_qq(value: str | None) -> str | None:
    value = (value or "").strip()
    return value if re.fullmatch(r"[1-9][0-9]{4,14}", value) else None


def avatar_hash(qq: str) -> str:
    return hashlib.sha256(qq.encode("utf-8")).hexdigest()


def _path(qq: str, ext: str) -> Path:
    return QQ_AVATAR_DIR / f"{avatar_hash(qq)}{ext}"


def download(qq: str):
    """从固定镜像拉取头像，返回 (bytes, media_type)；任何异常由调用方处理"""
    with requests.Session() as session:
        session.headers["User-Agent"] = "class-oa/qq-avatar"
        # 官方生成工具也需要此步骤：SHA-256 无法直接反推出 QQ 号。
        with session.get(
            ORIGIN + "/qq/index.php", params={"action": "generate", "qq": qq},
            timeout=REQUEST_TIMEOUT, allow_redirects=False,
        ) as response:
            response.raise_for_status()
            if not response.json().get("success"):
                raise ValueError("头像服务未返回成功")
        # 目标只能是固定服务地址。禁止跟随重定向，限制响应体，避免头像成为任意代理。
        with session.get(
            f"{ORIGIN}/qq/{avatar_hash(qq)}?s=160",
            timeout=REQUEST_TIMEOUT, allow_redirects=False, stream=True,
        ) as response:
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


def _save(qq: str, data: bytes, media_type: str) -> None:
    ext = _EXT_OF_MEDIA[media_type]
    QQ_AVATAR_DIR.mkdir(parents=True, exist_ok=True)
    target = _path(qq, ext)
    temp = target.with_name(f"{target.name}.{threading.get_ident()}.tmp")
    temp.write_bytes(data)
    os.replace(temp, target)
    # 换了图片格式时把旧后缀的缓存删掉，读取时不会拿到过期内容
    for old_ext in _MEDIA:
        if old_ext != ext:
            _path(qq, old_ext).unlink(missing_ok=True)


def cached(qq: str | None):
    """读取已缓存的头像，返回 (bytes, media_type)；没有缓存返回 None"""
    if not qq:
        return None
    for ext, media_type in _MEDIA.items():
        try:
            file = _path(qq, ext)
            if file.is_file():
                return file.read_bytes(), media_type
        except OSError:
            continue
    return None


def version(qq: str | None) -> str | None:
    """缓存文件修改时间当 URL 版本号：刷新后地址跟着变，绕过浏览器旧图缓存"""
    if not qq:
        return None
    for ext in _MEDIA:
        try:
            return str(_path(qq, ext).stat().st_mtime_ns)
        except OSError:
            continue
    return None


def fetch_now(qq: str) -> bool:
    """用户主动操作（打开开关 / 点刷新）时同步拉一次；成功写缓存返回 True"""
    try:
        data, media_type = download(qq)
    except Exception:
        return False
    try:
        _save(qq, data, media_type)
    except Exception:
        return False
    return True


def retry_in_background(qq: str, on_exhausted=None, delays=RETRY_DELAYS):
    """首次失败后后台再试到 ATTEMPTS 次；全失败调用 on_exhausted（用于静默关开关）

    返回后台线程对象（测试可 join）。
    """
    with _lock:
        if qq in _pending:
            return None
        _pending.add(qq)

    def worker():
        try:
            for delay in tuple(delays)[: ATTEMPTS - 1]:
                time.sleep(delay)
                if fetch_now(qq):
                    return
        finally:
            with _lock:
                _pending.discard(qq)
        if on_exhausted:
            try:
                on_exhausted()
            except Exception:
                pass

    thread = threading.Thread(target=worker, name="qq-avatar-retry", daemon=True)
    thread.start()
    return thread
