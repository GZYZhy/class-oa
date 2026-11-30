"""扫描件增强：自动裁边 + 去阴影变白

算法逐行对应 `scripts/scan_prototype.py`（离线原型），搬进后端只改三处，
**判定参数和阈值一个都没动**：

1. 去掉文件读写，入口改成「字节进、字节出」，中间全是 numpy 数组；
2. 修掉 `seal_outside` 在 `return_mask=True` 时的提前返回 —— 原型里那几处
   `return rgb` 会让调用方的 `_, outside = ...` 抛 ValueError，只是实际素材
   恰好没走到那些分支；
3. 内部函数加下划线，对外只暴露 `enhance()`。

为什么不用深度模型：拿 DocAligner 的 lcnet100 在真实素材上实测过，四角偏差
60~650px，纸占画面越大越差，比下面这套按颜色找纸面的方案低 1.6~2.1 倍，还要
引入模型文件和 onnxruntime。这套虽然朴素，但在「纸=低饱和+够亮、桌面=高饱和」
这个实际分布上是稳的。
"""

import io

import cv2
import numpy as np
from PIL import Image, ImageFilter, ImageOps

# 长边上限。12MP 手机照片压到这里，内存和耗时可控，纸边信息也够用
MAX_SIDE = 2400

# 白化档位。preserve 给彩色卡面 / 蓝底证件用（见 _whiten）
STRENGTHS = ("light", "normal", "strong", "preserve")

# 解码后像素总量上限，拦住压缩炸弹式的 PNG（PIL 默认 8900 万像素，太松）
MAX_PIXELS = 50_000_000


def _decode(data: bytes) -> np.ndarray:
    """字节流 → RGB 数组（EXIF 转正 + 长边压到 MAX_SIDE）

    EXIF 转正是必须的：iPhone 竖拍的 JPEG 像素是横的、靠 Orientation 标记告诉
    浏览器转 90°，直接按像素处理会得到一张躺倒的纸，四角判定全错。
    """
    with Image.open(io.BytesIO(data)) as im:
        if im.width * im.height > MAX_PIXELS:
            raise ValueError("图片像素数超出上限")
        im = ImageOps.exif_transpose(im).convert("RGB")
        w, h = im.size
        if max(w, h) > MAX_SIDE:
            scale = MAX_SIDE / max(w, h)
            im = im.resize(
                (max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS
            )
        # 下游有原地写（scan[outside] = 251），拷一份免得踩到只读视图
        return np.asarray(im).copy()


def _encode_jpeg(arr: np.ndarray, quality: int = 88) -> bytes:
    buf = io.BytesIO()
    # subsampling=0（4:4:4）：这份产物替代扫描件，红章、蓝底纹这类纯色块
    # 在 4:2:0 下边缘会糊
    Image.fromarray(arr).save(buf, format="JPEG", quality=quality, subsampling=0)
    return buf.getvalue()


# ---------------- 四角检测 ----------------


def _order_points(pts):
    """左上/右上/右下/左下：按 y 分上下、组内按 x 排，比 sum-diff 写法抗旋转"""
    pts = np.array(pts, dtype=np.float32).reshape(4, 2)
    ys = np.argsort(pts[:, 1])
    top, bottom = pts[ys[:2]], pts[ys[2:]]
    top, bottom = top[np.argsort(top[:, 0])], bottom[np.argsort(bottom[:, 0])]
    return np.array([top[0], top[1], bottom[1], bottom[0]], dtype=np.float32)


def _angles_ok(pts, low=50.0, high=140.0):
    """四个内角都得像矩形，否则判失败走整图兜底"""
    for i in range(4):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % 4]
        v1, v2 = p0 - p1, p2 - p1
        n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
        if n1 < 1e-6 or n2 < 1e-6:
            return False
        cos = float(np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0))
        if not low <= np.degrees(np.arccos(cos)) <= high:
            return False
    return True


def _seam_strength(img, quad, band_ratio=0.03):
    """每条「边」内外两侧的颜色差，判断这条边是真分界还是糊出来的

    白瓷砖桌面上拍白纸时纸边在图像里根本不存在，Canny 会顺着瓷砖缝拼出一个像模
    像样的四边形，按它一裁就是裁缺。这里对每条边取中点，沿外法线各走 3% 对角长
    采样，两侧颜色接近就说明这条边不可信。
    """
    h, w = img.shape[:2]
    center = quad.mean(axis=0)
    step = float(np.hypot(w, h)) * band_ratio
    rgb = img.astype(np.float32)

    def pick(pt):
        x = int(np.clip(round(float(pt[0])), 0, w - 1))
        y = int(np.clip(round(float(pt[1])), 0, h - 1))
        return rgb[y, x]

    scores = []
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        mid = (a + b) / 2.0
        normal = mid - center
        normal = normal / (np.linalg.norm(normal) + 1e-6)
        along = b - a
        out_s = np.mean(
            [pick(mid + normal * step + along * t) for t in (-0.2, 0.0, 0.2)], axis=0
        )
        in_s = np.mean(
            [pick(mid - normal * step + along * t) for t in (-0.2, 0.0, 0.2)], axis=0
        )
        scores.append(float(np.linalg.norm(out_s - in_s)))
    return scores


def _paper_mask(rgb, sat_max=80, val_min=90):
    """纸 = 低饱和 + 够亮。蓝桌布、木桌、深色桌面都落在掩码外"""
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    return ((hsv[:, :, 1] < sat_max) & (hsv[:, :, 2] > val_min)).astype(np.uint8)


def _paper_blob(mask, kernel=15):
    """闭运算填掉表格线和字，再取最大连通域：不然纸会被横竖线切成碎片"""
    filled = cv2.morphologyEx(
        mask, cv2.MORPH_CLOSE, np.ones((kernel, kernel), np.uint8)
    )
    count, labels, stats, _ = cv2.connectedComponentsWithStats(filled, 8)
    if count <= 1:
        return None, 0
    i = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    return (labels == i).astype(np.uint8), int(stats[i, cv2.CC_STAT_AREA])


def _page_from_color(small, min_area_ratio):
    """按颜色分界找纸面：底和纸明显不同色时才靠谱，同色（白纸白桌面）直接放弃"""
    blob, area = _paper_blob(_paper_mask(small))
    if blob is None:
        return None
    total = float(blob.size)
    if area < min_area_ratio * total or area > 0.97 * total:
        return None  # 太小 = 没找着纸；几乎铺满 = 纸和桌面同色，本来就没边可裁
    contours, _ = cv2.findContours(blob, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contour = max(contours, key=cv2.contourArea)
    quad = _order_points(cv2.boxPoints(cv2.minAreaRect(contour)).astype(np.float32))
    if not _angles_ok(quad, 30.0, 150.0):
        return None
    if cv2.contourArea(quad) > 0.97 * total:
        return None  # 纸顶满画面，没有可裁的余地
    return quad


def _page_from_edges(small, min_area_ratio, min_seam):
    """按边缘轮廓找纸面：颜色分不出来时的备份，要求四条边里至少三条是硬分界"""
    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_RGB2GRAY), (5, 5), 0)
    edges = cv2.Canny(gray, 40, 120)
    # 闭运算把断掉的纸边连起来：手机照片边缘常被阴影切出缺口
    edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)

    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    min_area = small.shape[0] * small.shape[1] * min_area_ratio
    best, best_area = None, 0.0
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < min_area:
            continue
        approx = cv2.approxPolyDP(contour, 0.02 * cv2.arcLength(contour, True), True)
        if len(approx) == 4 and cv2.isContourConvex(approx):
            pts = _order_points(approx.reshape(4, 2))
        else:
            # 轮廓被阴影/卷角打断成五边以上时 approxPolyDP 会削掉一个角——那正是
            # 「裁缺」。退回最小外接矩形，一定把整块轮廓包住，多留的背景交给
            # seal_outside 抹掉；宁可多留，不能少留。
            pts = _order_points(
                cv2.boxPoints(cv2.minAreaRect(contour)).astype(np.float32)
            )
        if not _angles_ok(pts):
            continue
        box_area = cv2.contourArea(pts)
        if box_area > best_area:
            best, best_area = pts, box_area
    if best is None:
        return None
    if sum(s >= min_seam for s in _seam_strength(small, best)) < 3:
        return None  # 分界不明显（白纸拍白桌面），不认这个四边形
    if cv2.contourArea(best) > 0.97 * small.shape[0] * small.shape[1]:
        return None  # 框几乎等于整幅画面，说明捡到的是画面边界，不裁
    return best


def detect_page(img, min_area_ratio=0.15, work_side=800, min_seam=45.0):
    """找纸面四角（原图坐标）；找不到返回 None。在 800px 缩小图上跑，耗时几毫秒

    先按颜色找：纸是「低饱和 + 够亮」，桌面几乎都不满足，分界明显时这条比 Canny
    稳得多——Canny 在弱对比的纸角连不出闭合四边形，反过来还会顺着桌面纹理拼出
    一个假的四边形，一裁就是裁缺。颜色这条路失败才退回边缘轮廓。
    """
    h, w = img.shape[:2]
    scale = work_side / max(h, w) if max(h, w) > work_side else 1.0
    small = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

    quad = _page_from_color(small, min_area_ratio)
    if quad is None:
        quad = _page_from_edges(small, min_area_ratio, min_seam)
    return None if quad is None else quad / scale


# ---------------- 透视矫正 ----------------


def warp_page(img, quad, bleed_ratio=0.05):
    """四角拉成正视图。四角先向外扩，宁可把纸外背景带进来，也不内缩切掉贴边的内容

    原型一开始按 1% 内缩，考勤表那种标题离纸顶只有 1% 的排版，加上检测本身偏内
    1~2%，直接把标题切掉半行。改成外扩后由 seal_outside 在变白后按纸色判定，
    再抹掉外缘。
    """
    center = quad.mean(axis=0, keepdims=True)
    tl, tr, br, bl = center + (quad - center) * (1.0 + bleed_ratio)
    width = max(int(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl))), 1)
    height = max(int(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl))), 1)
    dst = np.array(
        [[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], np.float32
    )
    matrix = cv2.getPerspectiveTransform(np.array([tl, tr, br, bl], np.float32), dst)
    return cv2.warpPerspective(
        img, matrix, (width, height),
        flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE,
    )


def seal_outside(rgb, min_paper=0.45, return_mask=False, protect=0.0):
    """抹掉外扩带进来的纸外背景：只抹「从画面边一路走得到的非纸区域」

    判据是「够亮 + 不鲜艳」，在变白之前的原图上跑——变白会把纸外的深色背景一起
    提亮，蓝桌布褪成淡蓝条纹，反而分不出来。先把表格线闭运算填掉，再从画面外圈做
    连通域扩散：和画面边不连通的非纸块（纸上的黑字、红章、照片）一律不碰，所以
    不会抹掉内容；纸顶满画面时外面没有可扩散区域，等于不抹。用连通域而不是外接
    框，是因为纸在照片里是斜的，轴对齐的框抹不掉四个角上的三角形背景。
    """

    def _skip():
        # 提前返回统一走这里：return_mask 要的是 (图, 掩码) 元组，
        # 直接 return rgb 会让调用方 `_, outside = ...` 抛 ValueError
        return (rgb, None) if return_mask else rgb

    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    chroma, value = hsv[:, :, 1], hsv[:, :, 2]
    paper = ((value > 70) & (chroma < 80)).astype(np.uint8)
    if paper.mean() < min_paper:
        return _skip()  # 整张图都不像纸，判据失效，不抹
    # 核只用来填表格线（2~4px）：太大了会把纸边外那些细条纹一起填成「纸」，
    # 它们一进纸区就与画面边断开，外侧背景反而抹不掉
    paper = cv2.morphologyEx(paper, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    # 闭运算顺手会把纸边外的蓝色细条也填成纸，按「明显有彩色就不可能是白纸」
    # 退回非纸。只在画面最外 2% 的带里做：印着蓝底纹的证件、蓝墨水手写都会整片
    # 满足「有彩色」，不设范围的话它们一被退回就连通到画面边，整块内容被抹白。
    band = np.zeros_like(paper)
    edge = max(int(min(paper.shape) * 0.02), 2)
    band[:edge] = band[-edge:] = 1
    band[:, :edge] = band[:, -edge:] = 1
    paper[(chroma > 110) & (band > 0)] = 0

    padded = cv2.copyMakeBorder(paper, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    _, labels = cv2.connectedComponents(padded, 8)
    outside = (labels == labels[0, 0])[1:-1, 1:-1]
    share = float(outside.mean())
    if share < 0.002:
        return _skip()  # 纸贴到画面边了，没有外侧背景可抹
    if share > 1.0 - min_paper:
        return _skip()  # 外侧比纸还多，判据跑偏，宁可不抹

    mask = outside.astype(bool)
    # 纸边那一圈是抗锯齿过渡：蓝桌布渗进来的细线、纸自身的暗边，按「像不像干净纸」
    # 单独判不出来。从已抹区域往里长 4px，只吃暗的和有彩色的像素，正常纸面不吃。
    dirty = ((value < 200) | (chroma > 80)).astype(np.uint8)
    frontier = outside.astype(np.uint8)
    for _ in range(4):
        frontier = cv2.dilate(frontier, np.ones((3, 3), np.uint8)) & dirty
        mask |= frontier.astype(bool)
    if protect > 0.0:
        # 纸本身带彩色底纹时（半透明证件），底纹会和画面边连成一片，一路抹进纸里。
        # warp 时纸边被外扩 5%，落在画面内缩 4.5% 处，所以只允许抹最外那条带。
        h, w = mask.shape
        ph, pw = max(int(h * protect), 1), max(int(w * protect), 1)
        mask[ph:-ph, pw:-pw] = False

    out = rgb.copy()
    out[mask] = 251
    return (out, mask) if return_mask else out


# ---------------- 白化 ----------------


def _stretch_contrast(rgb):
    """按亮度 2%/98% 分位拉伸；用亮度算 gain 再乘回 RGB，红章不会被拉灰"""
    lum = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    low, high = np.percentile(lum, 2), np.percentile(lum, 98)
    if high - low < 1.0:
        return rgb.astype(np.float32)
    return np.clip((rgb.astype(np.float32) - low) * (255.0 / (high - low)), 0, 255)


def whiten(img, strength="normal"):
    """背景归一化：估出「这张纸本来多亮」，逐像素除回去，阴影就平了

    纸在阴影里偏灰、灯下偏黄，但字迹与纸的比值稳定。闭运算把字吃掉得背景，
    颜色用同一比例缩放：去阴影同时保住红章、荧光笔的颜色。

    strength="preserve" 是给彩色卡面、蓝底纹证件这类「本来就不是白纸」的图用的：
    局部背景归一化会把整片浅蓝底纹当阴影除成白色，卡面质感全丢，所以只做一次
    全局白点校正，颜色和层次尽量保持原样。
    """
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.float32)
    h, w = gray.shape
    # 跟短边走：太小压不住阴影，太大会把字算进背景
    k = int(max(15, min(h, w) * 0.06)) | 1
    if strength == "light":
        bg = cv2.GaussianBlur(gray, (0, 0), max(1.0, k / 4))
    elif strength == "preserve":
        # 用 99.5% 分位而不是 95%：这类图的底纹本身就占了大半面积，95% 分位落在
        # 底纹上，除回去等于把整张卡提亮一档。取最亮的纸面当白点，等于基本不动它。
        bg = np.full_like(gray, max(float(np.percentile(gray, 99.5)), 1.0))
    else:
        # 先闭运算让亮纸包住字迹，再高斯抹平，字周围才不会有光晕
        bg = cv2.GaussianBlur(
            cv2.morphologyEx(
                gray, cv2.MORPH_CLOSE,
                cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)),
            ),
            (0, 0), max(1.0, k / 4),
        )
    normalized = np.clip(gray / np.maximum(bg, 20.0) * 255.0, 0, 255)
    ratio = (normalized / np.maximum(gray, 1.0))[..., None]
    out = np.clip(img.astype(np.float32) * ratio, 0, 255)
    if strength not in ("light", "preserve"):
        out = _stretch_contrast(out)
    if strength == "strong":
        out = np.clip((out / 255.0) ** 1.15 * 255.0, 0, 255)

    pil = Image.fromarray(out.astype(np.uint8))
    # preserve 要轻：彩色卡面的细字笔画只有一两像素，锐化过头会在旁边炸出白边，
    # 缩小看就是「字被洗掉了」
    percent = {"strong": 180, "normal": 80, "preserve": 25}.get(strength, 40)
    pil = pil.filter(
        ImageFilter.UnsharpMask(
            radius=1 if strength == "light" else 2, percent=percent, threshold=3
        )
    )
    return np.asarray(pil)


def trim_by_content(scan, margin_ratio=0.05, keep_min_ratio=0.55):
    """纸边没拍全时的兜底：按「墨迹在哪」裁掉外围，再把最外一圈刷成纸色

    门诊证明这类照片是常态：纸占满画面、四个角有两个在画面外，纸边和桌面又都是
    白的，Canny 一条竖线都找不到（实测 33 条线全是水平文字行）。既然找不到纸边，
    就反过来用内容定边界——变白之后纸是纯白，字、印章、签名都比背景暗，它们的
    外接框加一圈边距，就是这张图有用的部分。
    """
    gray = cv2.cvtColor(scan, cv2.COLOR_RGB2GRAY)
    sat = cv2.cvtColor(scan, cv2.COLOR_RGB2HSV)[:, :, 1]
    ink = ((gray < 205) | (sat > 60)).astype(np.uint8)
    ink = cv2.dilate(ink, np.ones((5, 5), np.uint8))  # 笔画先连成块

    h, w = gray.shape
    total, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    # 只认够大的块：桌面上的小斑点膨胀后也就几十像素，文字/印章都在几百以上
    keep = [
        i for i in range(1, total) if stats[i, cv2.CC_STAT_AREA] >= h * w * 0.0003
    ]
    if not keep:
        return scan

    xs = np.concatenate([
        np.arange(stats[i, cv2.CC_STAT_LEFT], stats[i, cv2.CC_STAT_LEFT] + stats[i, cv2.CC_STAT_WIDTH])
        for i in keep
    ])
    ys = np.concatenate([
        np.arange(stats[i, cv2.CC_STAT_TOP], stats[i, cv2.CC_STAT_TOP] + stats[i, cv2.CC_STAT_HEIGHT])
        for i in keep
    ])
    m = int(min(h, w) * margin_ratio)
    x0, y0 = max(int(xs.min()) - m, 0), max(int(ys.min()) - m, 0)
    x1, y1 = min(int(xs.max()) + m, w), min(int(ys.max()) + m, h)
    if (x1 - x0) * (y1 - y0) < keep_min_ratio * h * w:
        return scan  # 内容本来就铺满，裁了也白裁

    out = scan[y0:y1, x0:x1].copy()
    # 边缘一圈刷白：桌面花纹被放大后是灰噪点
    bleed = max(int(min(out.shape[:2]) * 0.015), 2)
    out[:bleed], out[-bleed:], out[:, :bleed], out[:, -bleed:] = 250, 250, 250, 250
    return out


# ---------------- 对外入口 ----------------


def trim_bleed(scan, outside=None, limit_ratio=0.12, pad=2):
    """裁掉 warp 外扩带留下的白边

    warp_page 把四角外扩 5%，为的是防检测偏内把纸顶的标题切掉；代价是纸外面必然
    带进来一圈背景。seal_outside 把那圈抹成 251，不裁掉就是一条白边 —— 看着像
    「裁完边拿白的填上了」。

    优先用 `outside` 掩码：整行 / 整列都是「纸外背景」才裁，纸自己的留白动不到。
    没有掩码（纸边没拍全、判据失效）时退回白像素判定。每边最多收 limit_ratio，
    防止整页大白底被裁得只剩中间一块。
    """
    h, w = scan.shape[:2]
    limit_y, limit_x = max(int(h * limit_ratio), 1), max(int(w * limit_ratio), 1)

    def run(flags, limit):
        n = 0
        while n < limit and flags[n]:
            n += 1
        return n

    if outside is not None and outside.any():
        rows = outside.mean(axis=1) > 0.99
        cols = outside.mean(axis=0) > 0.99
    else:
        # 允许 1% 的杂点：纸边抹白处总有几像素插值过渡，卡「全白」会一条都裁不动
        white = np.all(scan >= 245, axis=2)
        rows, cols = white.mean(axis=1) > 0.99, white.mean(axis=0) > 0.99

    top, bottom = run(rows, limit_y), run(rows[::-1], limit_y)
    left, right = run(cols, limit_x), run(cols[::-1], limit_x)
    if not (top or bottom or left or right):
        return scan

    # 留两个像素的纸边，边缘不做成刀切
    top, left = max(top - pad, 0), max(left - pad, 0)
    bottom, right = max(bottom - pad, 0), max(right - pad, 0)
    if h - top - bottom < h * 0.5 or w - left - right < w * 0.5:
        return scan
    return scan[top:h - bottom, left:w - right]


def enhance(data: bytes, strength: str = "normal", crop: bool = True):
    """一次跑完：解码 → 找纸面 → 透视矫正 → 抹背景 → 白化

    返回 (JPEG 字节, 元信息)。纯内存处理，不落盘 —— 调用方拿到字节直接回给浏览器。

    `strength` 只是「建议档位」：检测到纸面本身带颜色时，normal 会被降级成
    preserve（见下面的 colored 判定），所以返回的元信息里给的是**实际生效**的档位。
    """
    if strength not in STRENGTHS:
        raise ValueError(f"未知的白化档位：{strength}")

    img = _decode(data)
    quad = detect_page(img) if crop else None
    cropped = warp_page(img, quad) if quad is not None else img

    outside = None
    if quad is not None:
        # 纸面带明显颜色（蓝底证件、彩色表单）：白纸的色度中位在 5 以内，超过 20
        # 说明底色本来就有色，既不能按白纸归一化（整片洗白），底纹还会连着背景
        # 一起被抹掉，所以白化降级、抹除也只允许动最外那条边
        hsv = cv2.cvtColor(cropped, cv2.COLOR_RGB2HSV)
        pmask = _paper_mask(cropped)
        colored = bool(
            pmask.mean() > 0.3 and np.median(hsv[:, :, 1][pmask > 0]) > 20
        )
        _, outside = seal_outside(
            cropped, return_mask=True, protect=0.042 if colored else 0.0
        )
        if colored and strength == "normal":
            strength = "preserve"

    # 白化必须吃原图：先抹白再白化的话，那片人工白会带偏背景估计，整张纸发灰
    scan = whiten(cropped, strength)
    if outside is not None:
        scan = scan.copy()
        scan[outside] = 251  # 外扩带进来的背景，放在白化之后抹
        scan = trim_bleed(scan, outside)  # 抹白的那圈别留着，收掉才是干净的纸边
    elif crop:
        scan = trim_by_content(scan)  # 纸边界找不到时，退而用内容包围盒兜底

    return _encode_jpeg(scan), {
        "cropped": quad is not None,
        "strength": strength,
        "width": int(scan.shape[1]),
        "height": int(scan.shape[0]),
        "source_width": int(img.shape[1]),
        "source_height": int(img.shape[0]),
    }
