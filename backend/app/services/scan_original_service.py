"""处理后材料的原图副本：与现有 UUID 文件配对存放，不改变历史记录或附件下标。"""
import io
import json
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse
from PIL import Image

MAX_BYTES = 50 * 1024 * 1024


def original_label(name):
    path = Path(name or "图片.jpg")
    return f"{path.stem}（原图）{path.suffix}"


def original_paths(directory, stored):
    name = Path(stored).name
    return directory / (name + ".original"), directory / (name + ".original.json")


async def save_original(directory, stored, upload):
    if upload is None:
        return
    data = await upload.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(400, "原图为空或超过50MB")
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP", "BMP", "GIF"}:
                raise ValueError("unsupported image")
            media_type = Image.MIME[image.format]
            image.verify()
    except Exception:
        raise HTTPException(400, "原图必须是有效图片") from None
    raw, metadata = original_paths(directory, stored)
    try:
        raw.write_bytes(data)
        metadata.write_text(json.dumps({"name": Path(upload.filename or "图片.jpg").name[:200], "media_type": media_type}, ensure_ascii=False), encoding="utf-8")
    except BaseException:
        raw.unlink(missing_ok=True)
        metadata.unlink(missing_ok=True)
        raise


def original_info(directory, stored):
    if not stored or not isinstance(stored, (str, Path)):
        return None
    raw, metadata = original_paths(directory, stored)
    try:
        if not raw.is_file() or metadata.stat().st_size > 4096:
            return None
        info = json.loads(metadata.read_text(encoding="utf-8"))
        return {"file": raw.name, "name": original_label(info["name"]), "size": raw.stat().st_size,
                "media_type": info["media_type"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def remove_with_original(directory, stored):
    if not stored:
        return
    (directory / Path(stored).name).unlink(missing_ok=True)
    for path in original_paths(directory, stored):
        path.unlink(missing_ok=True)


def original_response(directory, stored):
    info = original_info(directory, stored)
    if not info:
        raise HTTPException(404, "原图不存在")
    return FileResponse(directory / info["file"], filename=info["name"], media_type=info["media_type"], headers={"X-Content-Type-Options": "nosniff"})
