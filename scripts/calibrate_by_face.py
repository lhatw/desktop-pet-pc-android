# -*- coding: utf-8 -*-
"""以「脸部上沿 + 脸宽」为基准标定嘴部（脸宽在 7 套里最稳定）

嘴位置经验关系（由水手服实测 px=(251,210) 反推）：
    mouth_x = face_cx - 0.028 * face_w
    mouth_y = face_top + 0.692 * face_w
"""
import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
from PIL import Image
from PyQt5.QtCore import Qt, QRectF
from PyQt5.QtGui import QImage, QPainter, QColor, QFont, QPen, QPixmap
from PyQt5.QtWidgets import QApplication

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RIG = os.path.join(ROOT, "assets", "rig")
OUTFITS = ["uniform", "summer", "winter", "dress", "pajama", "maid", "lolita"]

KX = -0.028
KY = 0.692


def skin_mask(rgb):
    r, g, b = rgb[..., 0].astype(np.int16), rgb[..., 1].astype(np.int16), rgb[..., 2].astype(np.int16)
    return (r > 230) & (g > 198) & (g < 246) & (b > 182) & (b < 240) & \
           ((r - g) > 5) & ((g - b) > -2)


def face_info(path):
    arr = np.array(Image.open(path).convert("RGBA"))
    h, w = arr.shape[:2]
    m = skin_mask(arr[..., :3])
    m[int(h * 0.52):] = False
    m[arr[..., 3] < 128] = False
    ys, xs = np.nonzero(m)
    if xs.size < 200:
        return None
    x_lo, x_hi = np.percentile(xs, [3, 97])
    y_lo = float(np.percentile(ys, 3))
    return dict(w=w, h=h, cx=float(np.median(xs)), face_w=float(x_hi - x_lo), top=y_lo)


def main():
    infos, result = {}, {}
    for o in OUTFITS:
        p = os.path.join(RIG, o, "body.png")
        if not os.path.exists(p):
            continue
        fi = face_info(p)
        if not fi:
            print(f"[{o}] FAILED")
            continue
        mx = fi["cx"] + KX * fi["face_w"]
        my = fi["top"] + KY * fi["face_w"]
        infos[o] = (fi, mx, my)
        result[o] = {"x": round(mx / fi["w"], 4), "y": round(my / fi["h"], 4)}
        print(f"[{o}] {fi['w']}x{fi['h']} face_w={fi['face_w']:.0f} top={fi['top']:.0f} "
              f"-> mouth=({mx:.0f},{my:.0f}) ratio=({result[o]['x']:.3f},{result[o]['y']:.3f})")

    with open(os.path.join(RIG, "mouth.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print("wrote mouth.json")

    # 校验图：4列2行网格，脸部区域放大
    app = QApplication(sys.argv)
    ZOOM = 3.2
    cells = []
    for o, (fi, mx, my) in infos.items():
        img = QImage(os.path.join(RIG, o, "body.png"))
        w, h = fi["w"], fi["h"]
        x0, x1 = int(w * 0.26), int(w * 0.78)
        y0, y1 = int(h * 0.26), int(h * 0.43)
        crop = img.copy(x0, y0, x1 - x0, y1 - y0)
        crop = crop.scaled(int(crop.width() * ZOOM), int(crop.height() * ZOOM),
                           Qt.KeepAspectRatio, Qt.SmoothTransformation)
        cells.append((o, QPixmap.fromImage(crop), x0, y0, mx, my))

    cols = 4
    rows = (len(cells) + cols - 1) // cols
    cw = max(c[1].width() for c in cells)
    ch = max(c[1].height() for c in cells)
    pad = 10
    sheet = QImage(cols * (cw + pad) + pad, rows * (ch + pad + 18) + pad,
                   QImage.Format_ARGB32)
    sheet.fill(QColor(248, 248, 250, 255))
    p = QPainter(sheet)
    p.setRenderHint(QPainter.Antialiasing)
    for i, (o, crop, x0, y0, mx, my) in enumerate(cells):
        r, c = divmod(i, cols)
        ox = pad + c * (cw + pad)
        oy = pad + r * (ch + pad + 18)
        p.drawPixmap(ox, oy, crop)
        px = ox + (mx - x0) * ZOOM
        py = oy + (my - y0) * ZOOM
        p.setPen(QPen(QColor(255, 0, 0, 240), 2))
        p.drawEllipse(QRectF(px - 10, py - 10, 20, 20))
        p.drawLine(int(px - 22), int(py), int(px + 22), int(py))
        p.drawLine(int(px), int(py - 22), int(px), int(py + 22))
        p.setPen(QColor(30, 30, 30))
        p.setFont(QFont("Microsoft YaHei", 9, QFont.Bold))
        p.drawText(ox, oy + ch + 14, o)
    p.end()
    out = os.path.join(RIG, "_mouth_check.png")
    sheet.save(out)
    print("check ->", out, sheet.width(), sheet.height())


if __name__ == "__main__":
    main()
