"""扫描件处理：把手机拍的纸变成扫描件

两个处理接口（`/enhance` 裁边+白化、`/whiten` 只白化）加一份档位清单，同步处理、
不落盘 —— 产出的字节直接回给浏览器，服务端不留痕。所以没有列表、没有删除、没有
历史记录，也就没有越权访问别人扫描件的问题。

**必须用 def 而不是 async def**：裁边和白化是纯 CPU 的 numpy/OpenCV 计算，
单张 2400px 要几十到几百毫秒。写成 async 会把这几十毫秒的算力压在事件循环
上，期间所有请求（包括别人的登录）一起卡住；写成 def，FastAPI 会自动丢进
线程池，事件循环照常转。代价是线程池并发上限，考虑到单个班级的用量足够。
"""

from PIL import UnidentifiedImageError
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response

from ..models import User
from ..schemas import StrengthList
from ..services.scan_service import STRENGTHS, enhance
from .deps import get_current_user

router = APIRouter(prefix="/api/scan", tags=["扫描件"])

# 单张上传上限。手机原图一般在 3~12MB，20MB 留足余量；
# 再大基本就是误传了，读进内存再解码不值当
MAX_UPLOAD_BYTES = 20 * 1024 * 1024

# 下发给浏览器的图片类型。裁剪和白化必然改像素，
# 不复用原图的 PNG 无损（体积会胀几倍），统一出 JPEG
CONTENT_TYPE = "image/jpeg"

# 显式声明 200 是二进制。不写的话 OpenAPI 会按默认的 JSONResponse 描述，
# 前端照着 schema 去 expect JSON，接到的却是 JPEG 字节流
_BINARY_200 = {
    "description": "处理后的图片，不是 JSON",
    "content": {CONTENT_TYPE: {"schema": {"type": "string", "format": "binary"}}},
}


def _read_upload(file: UploadFile) -> bytes:
    """一次读完并卡上限。多读 1 字节来判断是否超限，避免先落盘再检查"""
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="上传的文件是空的"
        )
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"图片超过 {MAX_UPLOAD_BYTES // 1024 // 1024}MB 上限",
        )
    return data


def _run(data: bytes, strength: str, crop: bool) -> Response:
    """解码 → 处理 → 打包响应。两个接口共用，异常到状态码的映射也只写一遍"""
    try:
        jpeg, meta = enhance(data, strength=strength, crop=crop)
    except (UnidentifiedImageError, OSError):
        # UnidentifiedImageError 是 PIL 认不出格式；OSError 覆盖「文件头对但数据截断」
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="无法识别的图片格式，请上传 jpg / png / bmp / webp",
        )
    except ValueError as exc:
        # 像素数超上限这类「格式认得、但内容不能用」的情况
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=str(exc)
        )

    return Response(
        content=jpeg,
        media_type=CONTENT_TYPE,
        headers={
            "X-Scan-Cropped": "1" if meta["cropped"] else "0",
            "X-Scan-Strength": meta["strength"],
        },
    )


@router.post(
    "/enhance",
    summary="扫描件增强：自动裁边 + 去阴影变白",
    deprecated=True,
    response_class=Response,
    responses={200: _BINARY_200},
)
def enhance_scan(
    file: UploadFile = File(..., description="原始照片（jpg/png/bmp/webp）"),
    strength: str = Query(
        "normal",
        pattern="^(light|normal|strong|preserve)$",
        description="白化强度：light 轻 / normal 标准 / strong 强 / preserve 保色",
    ),
    crop: bool = Query(True, description="是否自动裁边（关掉就只做白化）"),
    _user: User = Depends(get_current_user),
):
    """已弃用，仅为兼容性保留。新页面使用浏览器本地扫描处理。

    需要登录；Cookie 会话和 Bearer 令牌均可，令牌权限取签发范围与账号角色中较低者。

    返回 image/jpeg 二进制而不是 JSON，前端拿 blob 直接 `URL.createObjectURL`。
    判定结果在响应头：`X-Scan-Cropped` 为 1 表示找到纸面并做了透视矫正，
    `X-Scan-Strength` 是实际生效的档位（彩色纸面会把 normal 自动降成 preserve）。
    """
    return _run(_read_upload(file), strength, crop)


@router.post(
    "/whiten",
    summary="扫描件提亮：只去阴影变白，不动画面几何",
    deprecated=True,
    response_class=Response,
    responses={200: _BINARY_200},
)
def whiten_scan(
    file: UploadFile = File(..., description="原始照片（jpg/png/bmp/webp）"),
    strength: str = Query(
        "normal",
        pattern="^(light|normal|strong|preserve)$",
        description="白化强度：light 轻 / normal 标准 / strong 强 / preserve 保色",
    ),
    _user: User = Depends(get_current_user),
):
    """已弃用，仅为兼容性保留。新页面使用浏览器本地扫描处理。

    需要登录。只做背景归一化，不找纸边、不透视矫正、不裁切，输出尺寸与原图一致。

    与 `/enhance?crop=false` 效果相同，保留独立路径以兼容旧客户端。

    返回 image/jpeg 二进制，`X-Scan-Strength` 是实际生效的档位。这个接口不看纸色、
    不会把 normal 自动降成 preserve（那一步依赖裁边后才知道的纸面区域），要保色
    就自己传 preserve，否则蓝底证件会被当阴影压白。
    """
    return _run(_read_upload(file), strength, crop=False)


@router.get("/strengths", summary="可用的白化档位", response_model=StrengthList, deprecated=True)
def list_strengths(_user: User = Depends(get_current_user)):
    """已弃用，仅为兼容性保留。旧客户端的白化档位清单，新页面不再调用。"""
    labels = {
        "light": "轻柔：只压一层阴影，适合本来就很白净的纸",
        "normal": "标准：常规白纸首选",
        "strong": "强力：重阴影、发黄的旧纸",
        "preserve": "保色：彩色卡面、蓝底证件，尽量不改动原色",
    }
    return {
        "strengths": [
            {"value": s, "label": labels[s], "default": s == "normal"}
            for s in STRENGTHS
        ]
    }
