"""扫描件处理接口：GET /api/scan/strengths、POST /api/scan/enhance、POST /api/scan/whiten

    cd backend && python -m pytest tests/test_scan_api.py -q

盯四件事：

1. **两条鉴权路都得通**：Cookie 会话和 `Authorization: Bearer` 令牌。令牌在
   deps 里会被降级成学生身份，扫描接口只要求「登录」，不该因为降级而 403。
2. **真的裁了**：白纸放蓝底上，返回图的尺寸必须小于原图，且 X-Scan-Cropped=1。
3. **只白化那条路不碰几何**：尺寸必须等于原图，而且阴影真被压平了 —— 光断言
   尺寸会漏掉「原样返回」这种假通过。
4. **坏输入不能 500**：非图片 415、空文件 400、超限 413、非法档位 422。
"""

import io

from PIL import Image, ImageDraw, ImageStat

PW = "initpass123"
ADMIN = "2024000001"
ID_CARD = "110101200501010001"
ADMIN_PW = "010001"  # 初始密码 = 身份证后 6 位


def _scene(draw_box=(90, 120, 510, 680)) -> bytes:
    """白纸放蓝桌布上。

    选这个画面是因为它稳定命中「按颜色找纸面」那条判定：纸是低饱和+够亮，
    桌布是高饱和，分界干净，四角检测不会因为降噪而随机失效。
    """
    im = Image.new("RGB", (600, 800), (46, 96, 156))
    ImageDraw.Draw(im).rectangle(draw_box, fill=(252, 252, 250))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def _ready(backend, db):
    """走完初始化再返回。

    不初始化的话所有业务接口都是 403「初始化还没完成」—— 这跟鉴权无关，
    所以下面每个用例都必须先过这一关，否则测到的是 setup 守卫而不是扫描接口。
    """
    b = backend(db=db, BOOTSTRAP_PASSWORD=PW)
    assert b.login(password=PW).status_code == 200
    r = b.client.post(
        "/api/students", json={"student_no": ADMIN, "name": "甲", "id_card": ID_CARD}
    )
    assert r.status_code < 300, r.text
    r = b.client.post("/api/setup/finish", json={"admin_student_no": ADMIN})
    assert r.status_code == 200, r.text
    b.logout()
    assert b.login(student_no=ADMIN, password=ADMIN_PW).status_code == 200
    return b


def _upload(
    b,
    data=None,
    name="a.png",
    ctype="image/png",
    headers=None,
    path="/api/scan/enhance",
    **params,
):
    return b.client.post(
        path,
        files={"file": (name, _scene() if data is None else data, ctype)},
        params=params or None,
        headers=headers,
    )


# ---------- 鉴权 ----------


def test_requires_login(backend):
    """没有任何凭据：401，不能因为「只是转一下图片」就放开"""
    b = backend()
    assert _upload(b).status_code == 401


def test_cookie_session_crops(backend):
    """Cookie 会话可用，且真的裁掉了蓝桌布"""
    b = _ready(backend, "scan.db")

    r = _upload(b)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "image/jpeg"
    assert r.headers["X-Scan-Cropped"] == "1"

    out = Image.open(io.BytesIO(r.content))
    assert max(out.size) < 800, f"没裁边，还是原图尺寸 {out.size}"
    assert out.size[0] < out.size[1], "竖版照片裁完应当还是竖版"

    # 纸在 600×800 的画面里是 420×560；warp 外扩 5% 后约 441×588，抹白的
    # 那圈必须裁掉，否则手机上看到的就是一条白边（「拿白的填上了」）
    assert 400 <= out.size[0] <= 435, f"横向还带着外扩带：{out.size}"
    assert 535 <= out.size[1] <= 580, f"纵向还带着外扩带：{out.size}"

    # 四边只能吃到纸：背景蓝的 b-r 有 110，纸面接近 0
    rgb = out.convert("RGB")
    w, h = rgb.size
    edge = [rgb.getpixel((x, y)) for x in range(w) for y in (0, h - 1)]
    edge += [rgb.getpixel((x, y)) for y in range(h) for x in (0, w - 1)]
    assert max(b - r for r, _, b in edge) < 40, "边上还留着纸外的桌面"


def test_access_token_works(backend):
    """令牌可用：清掉 Cookie 只带 Bearer，接口只要求登录，不该 403"""
    b = _ready(backend, "scan_token.db")

    r = b.client.post(
        "/api/auth/tokens", json={"name": "扫描", "days": 30, "password": ADMIN_PW}
    )
    assert r.status_code == 200, r.text
    token = r.json()["token"]

    b.client.cookies.clear()  # 只靠令牌
    r = _upload(b, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "image/jpeg"


def test_strength_list_requires_login(backend):
    """档位清单也要登录——它本身没秘密，但没必要给匿名用户开一个口子"""
    b = backend()
    assert b.client.get("/api/scan/strengths").status_code == 401


# ---------- 参数 ----------


def test_crop_can_be_turned_off(backend):
    """crop=false 只白化不裁边：尺寸必须等于原图"""
    b = _ready(backend, "scan_nocrop.db")

    r = _upload(b, crop="false")
    assert r.status_code == 200, r.text
    assert r.headers["X-Scan-Cropped"] == "0"
    out = Image.open(io.BytesIO(r.content))
    assert out.size == (600, 800), f"关掉裁边后尺寸不该变：{out.size}"


def test_strength_list(backend):
    b = _ready(backend, "scan_list.db")

    r = b.client.get("/api/scan/strengths")
    assert r.status_code == 200, r.text
    data = r.json()
    values = [x["value"] for x in data["strengths"]]
    assert values == ["light", "normal", "strong", "preserve"]
    assert [x["value"] for x in data["strengths"] if x["default"]] == ["normal"]


def test_unknown_strength_is_rejected(backend):
    """档位用白名单卡在 schema 层：拼错的档位不该被悄悄当成 normal"""
    b = _ready(backend, "scan_bad.db")
    assert _upload(b, strength="ultra").status_code == 422


# ---------- 只白化 ----------


def _shadowed() -> bytes:
    """白纸一半压着阴影，纸上带几行字。

    字是必须的：whiten 末尾按 2%/98% 分位做对比度拉伸，整张图全是纸色时分位
    会挤在一起，拉伸反而把亮度拉塌；真实照片总有字，这个前提得复现出来。
    字从 y=60 起，顶上留一条干净窄带，下面按它比左右亮度。
    """
    im = Image.new("RGB", (600, 800), (198, 198, 196))
    d = ImageDraw.Draw(im)
    d.rectangle((300, 0, 600, 800), fill=(250, 250, 248))
    for y in range(60, 760, 60):
        d.rectangle((40, y, 560, y + 10), fill=(20, 20, 20))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def test_whiten_requires_login(backend):
    b = backend()
    assert _upload(b, path="/api/scan/whiten").status_code == 401


def test_whiten_keeps_geometry_and_flattens_shadow(backend):
    """不裁边：尺寸等于原图；同时左半边那片阴影要被推回纸色"""
    b = _ready(backend, "scan_whiten.db")

    r = _upload(b, data=_shadowed(), path="/api/scan/whiten")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "image/jpeg"
    assert r.headers["X-Scan-Cropped"] == "0"

    out = Image.open(io.BytesIO(r.content))
    assert out.size == (600, 800), f"只白化不该改尺寸：{out.size}"

    gray = out.convert("L")
    # 顶上那条窄带不压字，用它比左右亮度：阴影归一化后两侧应当一样白
    left = ImageStat.Stat(gray.crop((0, 0, 300, 40))).mean[0]
    right = ImageStat.Stat(gray.crop((300, 0, 600, 40))).mean[0]
    assert left > 240, f"阴影没被压掉，左半边还是 {left:.0f}"
    assert abs(left - right) < 15, f"左右还差 {abs(left - right):.0f}，阴影没抹平"


def test_whiten_rejects_unknown_strength(backend):
    b = _ready(backend, "scan_whiten_bad.db")
    assert _upload(b, path="/api/scan/whiten", strength="ultra").status_code == 422


# ---------- 坏输入 ----------


def test_rejects_non_image(backend):
    b = _ready(backend, "scan_mime.db")
    r = _upload(b, data=b"not an image at all", name="a.txt", ctype="text/plain")
    assert r.status_code == 415


def test_rejects_empty_file(backend):
    b = _ready(backend, "scan_empty.db")
    assert _upload(b, data=b"").status_code == 400


def test_rejects_oversize(backend):
    """超过 20MB 直接 413，不进解码器——解压炸弹就是从这个口子进来的"""
    b = _ready(backend, "scan_big.db")
    payload = b"\x89PNG" + b"0" * (20 * 1024 * 1024)
    assert _upload(b, data=payload).status_code == 413
