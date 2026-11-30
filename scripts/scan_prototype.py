#!/usr/bin/env python3
"""扫描件增强原型：自动裁边 + 去阴影变白（离线验证，不接后端）

用法：
    python scripts/scan_prototype.py 照片.jpg        # 单张
    python scripts/scan_prototype.py ~/Desktop/作业  # 整个目录
    python scripts/scan_prototype.py --demo           # 没素材，生成模拟斜拍图

输出到「输入所在目录/scan_out/」：xxx_crop.jpg（裁边）、xxx_scan.jpg（最终）、
xxx_compare.jpg（原图/裁边/最终 并排）。档位 --strength light|normal|strong。

依赖只在原型用到，未加进 backend/requirements.txt：
    pip install opencv-python-headless numpy pillow
"""

import argparse
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageFilter, ImageOps

MAX_SIDE = 2400
PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def load_rgb(path, max_side=MAX_SIDE):
    """EXIF 转正 + 长边压到 max_side（12MP 手机照片压下来，内存和耗时都稳）"""
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    w, h = im.size
    if max(w, h) > max_side:
        s = max_side / max(w, h)
        im = im.resize((max(1, round(w * s)), max(1, round(h * s))), Image.LANCZOS)
    return np.asarray(im)


def order_points(pts):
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
    """每条「边」内外两侧的颜色差，用来判断这条边是纸和桌面的真分界，还是糊出来的

    白瓷砖桌面上拍白纸时，纸边在图像里根本不存在，Canny 会顺着桌面瓷砖缝拼出
    一个像模像样的四边形——按它一裁就是裁缺。这里对每条边取中点，沿外法线各走
    3% 对角长采样，两侧颜色接近就说明这条边不可信。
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
        out_s = np.mean([pick(mid + normal * step + along * t) for t in (-0.2, 0.0, 0.2)], axis=0)
        in_s = np.mean([pick(mid - normal * step + along * t) for t in (-0.2, 0.0, 0.2)], axis=0)
        scores.append(float(np.linalg.norm(out_s - in_s)))
    return scores


def _paper_mask(rgb, sat_max=80, val_min=90):
    """纸 = 低饱和 + 够亮。蓝桌布、木桌、深色桌面都落在掩码外"""
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    return ((hsv[:, :, 1] < sat_max) & (hsv[:, :, 2] > val_min)).astype(np.uint8)


def _paper_blob(mask, kernel=15):
    """闭运算填掉表格线和字，再取最大连通域：不然纸会被横竖线切成碎片"""
    filled = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((kernel, kernel), np.uint8))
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
    quad = order_points(cv2.boxPoints(cv2.minAreaRect(contour)).astype(np.float32))
    if not _angles_ok(quad, 30.0, 150.0):
        return None
    if cv2.contourArea(quad) > 0.97 * total:
        return None  # 纸顶满画面，四边都贴边，没有可裁的余地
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
            pts = order_points(approx.reshape(4, 2))
        else:
            # 轮廓被阴影/卷角打断成五边以上时，approxPolyDP 会削掉一个角——那正是
            # 「裁缺」。退回最小外接矩形，它一定把整块轮廓包住，多留的背景交给
            # seal_outside 抹掉；宁可多留，不能少留。
            pts = order_points(cv2.boxPoints(cv2.minAreaRect(contour)).astype(np.float32))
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
        return None  # 框几乎等于整幅画面，说明捡到的是画面边界而不是纸边，不裁
    return best


def detect_page(img, min_area_ratio=0.15, work_side=800, min_seam=45.0):
    """找纸面四角（原图坐标）；找不到返回 None。在 800px 缩小图上跑，耗时几毫秒

    先按颜色找：纸是「低饱和 + 够亮」，桌面几乎都不满足，底和纸分界明显时这条
    比 Canny 稳得多——Canny 在弱对比的纸角连不出闭合四边形，反过来还会顺着桌面
    纹理拼出一个假的四边形，一裁就是裁缺。颜色这条路失败才退回边缘轮廓。
    """
    h, w = img.shape[:2]
    scale = work_side / max(h, w) if max(h, w) > work_side else 1.0
    small = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

    quad = _page_from_color(small, min_area_ratio)
    if quad is None:
        quad = _page_from_edges(small, min_area_ratio, min_seam)
    return None if quad is None else quad / scale


def warp_page(img, quad, bleed_ratio=0.05):
    """四角拉成正视图。四角先向外扩，宁可把纸外背景带进来，也不内缩切掉贴边的内容

    之前按 1% 内缩，考勤表那种标题离纸顶只有 1% 的排版，加上检测本身偏内 1~2%，
    直接把标题切掉半行。改成外扩后由 seal_outside() 在变白后按纸色判定再抹掉外缘。
    """
    center = quad.mean(axis=0, keepdims=True)
    tl, tr, br, bl = center + (quad - center) * (1.0 + bleed_ratio)
    width = max(int(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl))), 1)
    height = max(int(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl))), 1)
    dst = np.array([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], np.float32)
    matrix = cv2.getPerspectiveTransform(np.array([tl, tr, br, bl], np.float32), dst)
    return cv2.warpPerspective(img, matrix, (width, height), flags=cv2.INTER_CUBIC,
                               borderMode=cv2.BORDER_REPLICATE)


def seal_outside(rgb, min_paper=0.45, return_mask=False, protect=0.0):
    """抹掉外扩带进来的纸外背景：只抹「从画面边一路走得到的非纸区域」

    纸的判据是「够亮 + 不鲜艳」，在变白之前的原图上跑——变白会把纸外的深色背景
    一起提亮，蓝桌布褪成淡蓝条纹，反而分不出来。先把表格线闭运算填掉，再从画面
    外圈做连通域扩散：和画面边不连通的非纸块（纸上的黑字、红章、照片）一律不碰，
    所以不会抹掉内容；纸顶满画面时外面没有可扩散区域，等于不抹。用连通域而不是
    外接框，是因为纸在照片里是斜的，轴对齐的框抹不掉四个角上的三角形背景。
    """
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    chroma, value = hsv[:, :, 1], hsv[:, :, 2]
    paper = ((value > 70) & (chroma < 80)).astype(np.uint8)
    if paper.mean() < min_paper:
        return rgb  # 整张图都不像纸，判据失效，不抹
    # 核只用来填表格线（2~4px）：太大了会把纸边外那些细条纹一起填成「纸」，
    # 它们一进纸区就与画面边断开，外侧背景反而抹不掉。
    paper = cv2.morphologyEx(paper, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    # 闭运算顺手会把纸边外的蓝色细条也填成纸，这里按「明显有彩色就不可能是白纸」
    # 把它们退回非纸。只在画面最外 2% 的带里做：印着蓝色底纹的证件、蓝墨水手写
    # 都会整片满足「有彩色」，不设范围的话它们一被退回就连通到画面边，整块内容
    # 被抹成白色。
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
        return rgb  # 纸贴到画面边了，没有外侧背景可抹
    if share > 1.0 - min_paper:
        return rgb  # 外侧比纸还多，判据跑偏，宁可不抹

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
        # warp 时纸边被外扩 5%，落在画面内缩 4.5% 处，所以只允许抹最外那条带，
        # 内框一律保留。
        h, w = mask.shape
        ph, pw = max(int(h * protect), 1), max(int(w * protect), 1)
        mask[ph:-ph, pw:-pw] = False

    out = rgb.copy()
    out[mask] = 251
    return (out, mask) if return_mask else out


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
    k = int(max(15, min(h, w) * 0.06)) | 1  # 跟短边走：太小压不住阴影，太大会把字算进背景
    if strength == "light":
        bg = cv2.GaussianBlur(gray, (0, 0), max(1.0, k / 4))
    elif strength == "preserve":
        # 用 99.5% 分位而不是 95%：这类图的底纹本身就占了大半面积，95% 分位落在
        # 底纹上，除回去等于把整张卡提亮一档。取最亮的纸面当白点，等于基本不动它。
        bg = np.full_like(gray, max(float(np.percentile(gray, 99.5)), 1.0))
    else:
        # 先闭运算让亮纸包住字迹，再高斯抹平，字周围才不会有光晕
        bg = cv2.GaussianBlur(
            cv2.morphologyEx(gray, cv2.MORPH_CLOSE,
                             cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))),
            (0, 0), max(1.0, k / 4))
    normalized = np.clip(gray / np.maximum(bg, 20.0) * 255.0, 0, 255)
    ratio = (normalized / np.maximum(gray, 1.0))[..., None]
    out = np.clip(img.astype(np.float32) * ratio, 0, 255)
    if strength not in ("light", "preserve"):
        out = _stretch_contrast(out)
    if strength == "strong":
        out = np.clip((out / 255.0) ** 1.15 * 255.0, 0, 255)

    pil = Image.fromarray(out.astype(np.uint8))
    # preserve 要轻：彩色卡面的细字笔画只有一两像素，锐化过头会在旁边炸出白边，
    # 缩小看就是「字被洗掉了」。
    percent = {"strong": 180, "normal": 80, "preserve": 25}.get(strength, 40)
    pil = pil.filter(ImageFilter.UnsharpMask(
        radius=1 if strength == "light" else 2, percent=percent, threshold=3))
    return np.asarray(pil)


def trim_by_content(scan, margin_ratio=0.05, keep_min_ratio=0.55):
    """纸边没拍全时的兜底：按「墨迹在哪」裁掉外围，再把最外一圈刷成纸色

    门诊证明这类照片是常态：纸占满画面、四个角有两个在画面外，纸边和桌面
    又都是白的，Canny 一条竖线都找不到（实测 33 条线全是水平文字行）。
    既然找不到纸边，就反过来用内容定边界——变白之后纸是纯白，字、印章、
    签名都比背景暗，它们的外接框加一圈边距，就是这张图有用的部分。
    """
    gray = cv2.cvtColor(scan, cv2.COLOR_RGB2GRAY)
    sat = cv2.cvtColor(scan, cv2.COLOR_RGB2HSV)[:, :, 1]
    ink = ((gray < 205) | (sat > 60)).astype(np.uint8)
    ink = cv2.dilate(ink, np.ones((5, 5), np.uint8))  # 笔画先连成块

    h, w = gray.shape
    total, labels, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    # 只认够大的块：桌面上的小斑点膨胀后也就几十像素，文字/印章都在几百以上
    keep = [i for i in range(1, total) if stats[i, cv2.CC_STAT_AREA] >= h * w * 0.0003]
    if not keep:
        return scan

    xs = np.concatenate([np.arange(stats[i, cv2.CC_STAT_LEFT], stats[i, cv2.CC_STAT_LEFT] + stats[i, cv2.CC_STAT_WIDTH]) for i in keep])
    ys = np.concatenate([np.arange(stats[i, cv2.CC_STAT_TOP], stats[i, cv2.CC_STAT_TOP] + stats[i, cv2.CC_STAT_HEIGHT]) for i in keep])
    m = int(min(h, w) * margin_ratio)
    x0, y0 = max(int(xs.min()) - m, 0), max(int(ys.min()) - m, 0)
    x1, y1 = min(int(xs.max()) + m, w), min(int(ys.max()) + m, h)
    if (x1 - x0) * (y1 - y0) < keep_min_ratio * h * w:
        return scan  # 内容本来就铺满，裁了也白裁

    out = scan[y0:y1, x0:x1].copy()
    bleed = max(int(min(out.shape[:2]) * 0.015), 2)  # 边缘一圈刷白，桌面花纹被放大后是灰噪点
    out[:bleed], out[-bleed:], out[:, :bleed], out[:, -bleed:] = 250, 250, 250, 250
    return out


def save_jpeg(arr, path, quality=88):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr).save(path, quality=quality, subsampling=0)


def make_compare(images, labels, path, target_h=820):
    """左中右并排，中间留白条；标签用英文（cv2.putText 画不了中文）"""
    strips, gap = [], 10
    for img, label in zip(images, labels):
        h, w = img.shape[:2]
        resized = cv2.resize(img, (max(1, int(w * target_h / h)), target_h),
                             interpolation=cv2.INTER_AREA)
        bar = np.full((28, resized.shape[1], 3), 30, np.uint8)
        cv2.putText(bar, label, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
        strips.append(np.vstack([bar, resized]))
    canvas = np.full((target_h + 28, sum(s.shape[1] for s in strips) + gap * (len(strips) - 1), 3),
                     255, np.uint8)
    x = 0
    for strip in strips:
        canvas[:, x:x + strip.shape[1]] = strip
        x += strip.shape[1] + gap
    save_jpeg(canvas, path)


def make_demo(path):
    """模拟手持斜拍：白纸黑框 + 文字线 + 红章，投到带阴影偏黄的桌面上"""
    pw, ph = 1240, 1754
    page = np.full((ph, pw, 3), 252, np.uint8)
    cv2.rectangle(page, (70, 70), (pw - 70, ph - 70), (95, 95, 95), 3)
    cv2.putText(page, "CLASS 26-1  HOMEWORK", (110, 200), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (60, 60, 60), 3)
    rng = np.random.default_rng(7)
    y = 340
    for i in range(22):
        cv2.line(page, (110, y), (110 + int(pw - 220 - rng.integers(0, 380)), y),
                 (55, 55, 55), 9 if i % 7 else 11)
        y += 56 if i != 10 else 96
    # 注意颜色顺序：page 是 RGB 数组，cv2 按通道写入，想画红章就写 (205, 45, 45)
    cv2.circle(page, (pw - 300, ph - 330), 105, (205, 45, 45), 7)
    cv2.putText(page, "OK", (pw - 360, ph - 310), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (205, 45, 45), 6)
    cv2.line(page, (300, ph - 240), (pw - 380, ph - 240), (205, 45, 45), 4)

    cw, ch = 1600, 2100
    src = np.array([[0, 0], [pw - 1, 0], [pw - 1, ph - 1], [0, ph - 1]], np.float32)
    dst = np.array([[250, 210], [1290, 300], [1370, 1900], [180, 1780]], np.float32)
    matrix = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(page, matrix, (cw, ch))
    mask = cv2.warpPerspective(np.full((ph, pw), 255, np.uint8), matrix, (cw, ch))
    canvas = np.full((ch, cw, 3), 118, np.uint8)
    canvas[mask > 0] = warped[mask > 0]
    # 台灯在左上：越往右下越暗，整体再压一点黄
    yy, xx = np.mgrid[0:ch, 0:cw].astype(np.float32)
    shade = (1.12 - 0.5 * ((xx / cw) * 0.6 + (yy / ch) * 0.7))[..., None]
    canvas = np.clip(canvas.astype(np.float32) * shade, 0, 255).astype(np.uint8)

    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(canvas).save(path, quality=92)
    return path


def process(path, outdir, strength, no_crop, corners=None):
    t0 = time.time()
    img = load_rgb(path)
    t1 = time.time()
    if corners:
        # 手动四角按原图像素给，这里换算到压过尺寸的坐标
        with Image.open(path) as im:
            origin_w = ImageOps.exif_transpose(im).size[0]
        quad = np.array(corners, np.float32).reshape(4, 2) * (img.shape[1] / origin_w)
    else:
        quad = None if no_crop else detect_page(img)
    cropped = warp_page(img, quad) if quad is not None else img
    t2 = time.time()
    # 白化必须吃原图：先抹白再白化的话，那片人工白会带偏背景估计，整张纸发灰。
    outside = None
    if quad is not None:
        # 纸面带明显颜色（蓝底证件、彩色表单）：白纸的色度中位在 5 以内，超过 20
        # 说明底色本来就有色，既不能按白纸归一化（整片洗白），底纹还会连着背景
        # 一起被抹掉，所以白化降级、抹除也只允许动最外那条边。
        hsv = cv2.cvtColor(cropped, cv2.COLOR_RGB2HSV)
        pmask = _paper_mask(cropped)
        colored = bool(pmask.mean() > 0.3 and np.median(hsv[:, :, 1][pmask > 0]) > 20)
        _, outside = seal_outside(cropped, return_mask=True, protect=0.042 if colored else 0.0)
        if colored and strength == "normal":
            strength = "preserve"
    scan = whiten(cropped, strength)
    if outside is not None:
        scan = scan.copy()
        scan[outside] = 251  # 外扩带进来的背景，放在白化之后抹
    elif not no_crop:
        scan = trim_by_content(scan)  # 纸边界找不到时，退而用内容包围盒兜底
    t3 = time.time()

    stem = path.stem
    save_jpeg(cropped, outdir / f"{stem}_crop.jpg")
    save_jpeg(scan, outdir / f"{stem}_scan.jpg")
    make_compare([img, cropped, scan], ["ORIGINAL", "CROP", "SCAN"], outdir / f"{stem}_compare.jpg")

    print(f"[{path.name}] {img.shape[1]}x{img.shape[0]} -> {cropped.shape[1]}x{cropped.shape[0]}"
          f" | 裁边：{'命中' if quad is not None else '未命中，走整图'} | 白化：{strength}"
          f" | 读图 {t1 - t0:.2f}s 裁边 {t2 - t1:.2f}s 变白 {t3 - t2:.2f}s")
    return outdir / f"{stem}_compare.jpg"


def main():
    parser = argparse.ArgumentParser(description="扫描件增强原型：自动裁边 + 变白")
    parser.add_argument("input", nargs="?", help="图片或目录")
    parser.add_argument("-o", "--out", help="输出目录，默认 输入目录/scan_out")
    parser.add_argument("--strength", choices=["light", "normal", "strong"], default="normal")
    parser.add_argument("--no-crop", action="store_true", help="只变白，不自动裁边")
    parser.add_argument("--demo", action="store_true", help="生成一张模拟斜拍图并处理它")
    parser.add_argument("--corners",
                        help="手动指定纸张四角：x1,y1,x2,y2,x3,y3,x4,y4"
                             "（左上、右上、右下、左下，原图像素，可超出画面）")
    args = parser.parse_args()

    if not args.input and not args.demo:
        parser.error("给一个图片/目录，或者用 --demo 生成样例")

    corners = [float(v) for v in args.corners.split(",")] if args.corners else None
    if corners and len(corners) != 8:
        parser.error("--corners 要 8 个数字")

    if args.demo or not Path(args.input).exists():
        base = Path(args.out or (Path(args.input).parent if args.input else Path.cwd())) / "scan_out"
        target = make_demo(base / "demo_input.jpg")
        print(f"已生成模拟图：{target}")
        process(target, base, args.strength, args.no_crop, corners)
        return

    src = Path(args.input)
    outdir = Path(args.out) if args.out else (src if src.is_dir() else src.parent) / "scan_out"
    if src.is_file():
        process(src, outdir, args.strength, args.no_crop, corners)
        return

    files = sorted(p for p in src.iterdir()
                   if p.suffix.lower() in PHOTO_EXTENSIONS and not p.stem.endswith(
                       ("_crop", "_scan", "_compare", "_input")))
    if not files:
        print(f"{src} 下没有图片")
        return
    for p in files:
        process(p, outdir, args.strength, args.no_crop, corners)
    print(f"共 {len(files)} 张，输出在 {outdir}")


if __name__ == "__main__":
    main()
