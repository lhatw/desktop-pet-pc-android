# -*- coding: utf-8 -*-
"""把整张立绘切成 身体（完整） + 头部（软渐变上边）两层，并生成闭眼头部层

闭眼帧是单独生成的，人物位置和比例会漂移（实测最大宽度差 117px），
直接替换会导致「头突然变大一瞬间」。所以这里先按脸部对齐并缩放闭眼帧，
再切头部层。

原理：
  body.png = 原图完整保留（作为底），头部图层旋转时它填满接缝空洞；
  head.png = 只保留头顶到脖子以上的区域，底边用线性渐变过渡到透明，
             叠加在 body 上时视觉上等于原图，但可以独立旋转/位移。
"""
import math
import os

import numpy as np
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSET = os.path.join(ROOT, "assets")
RIG = os.path.join(ASSET, "rig")

CUT_RATIO = 0.40        # 脖子切割线（切在下巴与领口之间）
BLEND_RATIO = 0.035     # 渐变过渡带宽

OUTFITS = ["uniform", "summer", "winter", "dress", "pajama", "maid", "lolita"]


def src_path(outfit: str, name: str) -> str:
    if outfit == "uniform":
        return os.path.join(ASSET, f"{name}.png")
    return os.path.join(ASSET, "outfits", outfit, f"{name}.png")


def build_alpha_mask(w: int, h: int) -> np.ndarray:
    cut = h * CUT_RATIO
    blend = h * BLEND_RATIO
    ys = np.arange(h, dtype=np.float32).reshape(-1, 1)
    m = (cut + blend - ys) / (2 * blend)
    m = np.clip(m, 0.0, 1.0)
    return np.repeat(m, w, axis=1)


def skin_mask(rgb: np.ndarray) -> np.ndarray:
    r = rgb[..., 0].astype(np.int16)
    g = rgb[..., 1].astype(np.int16)
    b = rgb[..., 2].astype(np.int16)
    return (r > 230) & (g > 198) & (g < 246) & (b > 182) & (b < 240) & \
           ((r - g) > 5) & ((g - b) > -2)


def face_params(img: Image.Image):
    """返回脸部 (中心x, 宽度, 上沿y)，用于对齐两张漂移的图"""
    arr = np.array(img.convert("RGBA"))
    h, w = arr.shape[:2]
    m = skin_mask(arr[..., :3])
    m[int(h * 0.52):] = False
    m[arr[..., 3] < 128] = False
    ys, xs = np.nonzero(m)
    if xs.size < 200:
        return None
    x_lo, x_hi = np.percentile(xs, [3, 97])
    y_lo = float(np.percentile(ys, 3))
    return float(np.median(xs)), float(x_hi - x_lo), y_lo


def alpha_bbox(img: Image.Image):
    a = np.array(img.convert("RGBA"))[..., 3] > 8
    ys, xs = np.nonzero(a)
    if xs.size == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def detect_eyes(img: Image.Image):
    """按「脸中心 + 脸宽 + 嘴位」定位双眼包围盒"""
    arr = np.array(img.convert("RGBA"))
    h, w = arr.shape[:2]
    fp = face_params(img)
    if not fp:
        return []
    cx, face_w, top = fp
    mouth_y = top + 0.692 * face_w

    y0 = int(max(0, mouth_y - 0.30 * face_w))
    y1 = int(min(h, mouth_y - 0.02 * face_w))
    x0 = int(max(0, cx - 0.42 * face_w))
    x1 = int(min(w, cx + 0.42 * face_w))
    if y1 <= y0 or x1 <= x0:
        return []

    rgb = arr[..., :3].astype(np.int16)
    lum = rgb.mean(axis=2)
    alpha = arr[..., 3]
    dark = (lum < 130) & (alpha > 128)
    dark[:y0, :] = False
    dark[y1:, :] = False
    dark[:, :x0] = False
    dark[:, x1:] = False

    boxes = []
    for lo, hi in ((x0, int(cx)), (int(cx), x1)):
        ys, xs = np.nonzero(dark[:, lo:hi])
        if xs.size < 40:
            continue
        xs = xs + lo
        bx0, bx1 = np.percentile(xs, [2, 98])
        by0, by1 = np.percentile(ys, [2, 98])
        boxes.append((int(bx0), int(by0), int(bx1), int(by1)))
    return boxes


def skin_color(img: Image.Image):
    arr = np.array(img.convert("RGBA"))
    m = skin_mask(arr[..., :3]) & (arr[..., 3] > 200)
    if m.sum() < 50:
        return (250, 226, 214)
    px = arr[..., :3][m]
    return tuple(int(v) for v in np.median(px, axis=0))


def eye_boxes(img: Image.Image):
    """返回两只眼睛的标准框（中心取自检测，尺寸按脸宽推算）"""
    fp = face_params(img)
    found = detect_eyes(img)
    if not fp or len(found) < 2:
        return []
    _cx, fw, top = fp
    mouth_y = top + 0.692 * fw
    boxes = []
    for (x0, y0, x1, y1) in found:
        ecx = (x0 + x1) / 2.0
        ecy = (y0 + y1) / 2.0
        ecy = min(ecy, mouth_y - 0.16 * fw)
        ecy = max(ecy, mouth_y - 0.42 * fw)
        hw, hh = 0.215 * fw, 0.225 * fw
        boxes.append((int(ecx - hw), int(ecy - hh), int(ecx + hw), int(ecy + hh)))
    # 左到右排序，保证两只眼一一对应
    boxes.sort(key=lambda b: b[0])
    return boxes


def ring_skin_color(head: Image.Image, box) -> tuple:
    """取眼睛周围一圈的肤色中位数（含腮红），比整脸中位数更贴合"""
    arr = np.array(head.convert("RGBA"))
    h, w = arr.shape[:2]
    x0, y0, x1, y1 = box
    pad = int((x1 - x0) * 0.35)
    rx0, ry0 = max(0, x0 - pad), max(0, y0 - pad)
    rx1, ry1 = min(w, x1 + pad), min(h, y1 + pad)
    sub = arr[ry0:ry1, rx0:rx1]
    m = skin_mask(sub[..., :3]) & (sub[..., 3] > 200)
    # 排除眼睛框本身
    ib = np.zeros_like(m)
    ib[max(0, y0 - ry0):max(0, y1 - ry0), max(0, x0 - rx0):max(0, x1 - rx0)] = True
    m = m & ~ib
    if m.sum() < 30:
        return (250, 226, 214)
    px = sub[..., :3][m]
    return tuple(int(v) for v in np.median(px, axis=0))


def make_blink_head(head: Image.Image, blink: Image.Image = None) -> Image.Image:
    """在头部层上抹掉眼睛并绘制闭眼弧线（位置由脸宽/嘴位推算，尺寸恒定）"""
    from PIL import ImageFilter

    boxes = eye_boxes(head)
    if len(boxes) < 2:
        print("    ! 眼睛定位失败，本套不启用眨眼")
        return head.copy()

    out = head.copy()
    for (x0, y0, x1, y1) in boxes:
        bw, bh = max(2, x1 - x0), max(2, y1 - y0)
        base = ring_skin_color(out, (x0, y0, x1, y1))

        # 竖直渐变：上缘略暗（眼窝阴影）-> 下缘肤色
        grad = Image.new("RGBA", (bw, bh))
        gd = ImageDraw.Draw(grad)
        for i in range(bh):
            k = i / max(1, bh - 1)
            f = 0.94 + 0.06 * k
            c = tuple(max(0, min(255, int(v * f))) for v in base)
            gd.line([(0, i), (bw, i)], fill=c + (255,))

        m = Image.new("L", (bw, bh), 0)
        ImageDraw.Draw(m).rounded_rectangle(
            [0, 0, bw - 1, bh - 1], radius=int(min(bw, bh) * 0.42), fill=255)
        m = m.filter(ImageFilter.GaussianBlur(max(2, int(bw * 0.12))))
        out.paste(grad, (x0, y0), m)

        # 闭眼弧线（4 倍超采样）
        SS = 4
        n = 20
        cx = (x0 + x1) / 2.0
        half = bw * 0.40
        lid_y = y0 + bh * 0.60
        bow = bh * 0.16
        layer = Image.new("RGBA", (head.width * SS, head.height * SS), (0, 0, 0, 0))
        dl = ImageDraw.Draw(layer)
        pts = []
        for i in range(n + 1):
            t = i / n
            xx = (cx - half + 2 * half * t) * SS
            yy = (lid_y + bow * math.sin(math.pi * t)) * SS
            pts.append((xx, yy))
        dl.line(pts, fill=(78, 50, 44, 255),
                width=max(2, int(bh * 0.10 * SS)), joint="curve")
        out.alpha_composite(layer.resize(head.size, Image.LANCZOS))

    print(f"    blink(procedural): {len(boxes)} eyes")
    return out


def split(outfit: str):
    idle_path = src_path(outfit, "idle")
    blink_path = src_path(outfit, "blink")
    if not os.path.exists(idle_path):
        print(f"[{outfit}] idle missing, skip")
        return
    idle = Image.open(idle_path).convert("RGBA")
    w, h = idle.size
    mask = build_alpha_mask(w, h)

    arr = np.array(idle).astype(np.float32)
    head_arr = arr.copy()
    head_arr[..., 3] = arr[..., 3] * mask
    head = Image.fromarray(head_arr.astype(np.uint8), "RGBA")

    out_dir = os.path.join(RIG, outfit)
    os.makedirs(out_dir, exist_ok=True)
    idle.save(os.path.join(out_dir, "body.png"))
    head.save(os.path.join(out_dir, "head.png"))

    print(f"[{outfit}] {w}x{h} cut_y={int(h * CUT_RATIO)}")
    if os.path.exists(blink_path):
        blink = Image.open(blink_path).convert("RGBA")
        if blink.size != idle.size:
            blink = blink.resize(idle.size, Image.LANCZOS)
        blink_head = make_blink_head(head, blink)
    else:
        blink_head = head.copy()
    blink_head.save(os.path.join(out_dir, "head_blink.png"))
    print("    head+body+blink OK")


def main():
    os.makedirs(RIG, exist_ok=True)
    for o in OUTFITS:
        split(o)


if __name__ == "__main__":
    main()
