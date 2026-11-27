# -*- coding: utf-8 -*-
"""处理生成的素材：白底转透明、裁剪、统一尺寸"""
import os
from collections import deque

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.path.join(ROOT, "assets", "raw")
OUT_DIR = os.path.join(ROOT, "assets")
TARGET_H = 600  # 统一高度，主程序再按比例缩放


def has_transparent_bg(arr: np.ndarray) -> bool:
    """检查四角与四边中点是否已有透明像素"""
    h, w = arr.shape[:2]
    pts = [(0, 0), (0, w - 1), (h - 1, 0), (h - 1, w - 1),
           (h // 2, 0), (h // 2, w - 1), (0, w // 2), (h - 1, w // 2)]
    opaque = sum(1 for y, x in pts if arr[y, x, 3] > 200)
    return opaque <= 2  # 大部分边缘点透明 -> 已是透明背景


def floodfill_remove_white(arr: np.ndarray, thresh: float = 238.0) -> None:
    """从边缘泛洪填充，抠掉连通的白色背景（保护身上的白色水手服）"""
    h, w = arr.shape[:2]
    rgb_min = arr[..., :3].min(axis=2)
    white = rgb_min >= thresh

    visited = np.zeros((h, w), dtype=bool)
    dq = deque()

    for x in range(w):
        for y in (0, h - 1):
            if white[y, x] and not visited[y, x]:
                visited[y, x] = True
                dq.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if white[y, x] and not visited[y, x]:
                visited[y, x] = True
                dq.append((y, x))

    while dq:
        y, x = dq.popleft()
        for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if 0 <= ny < h and 0 <= nx < w and white[ny, nx] and not visited[ny, nx]:
                visited[ny, nx] = True
                dq.append((ny, nx))

    arr[..., 3][visited] = 0
    # 柔化边缘：与抠除区域相邻的近白像素降低透明度
    mask = visited
    near = np.zeros_like(mask)
    near[1:-1, 1:-1] = (mask[:-2, 1:-1] | mask[2:, 1:-1] | mask[1:-1, :-2] | mask[1:-1, 2:])
    edge_white = near & white & ~mask
    arr[..., 3][edge_white] = 96


def process(name: str, rel_dir: str = ""):
    path = os.path.join(RAW_DIR, rel_dir, f"{name}.png")
    img = Image.open(path).convert("RGBA")
    arr = np.array(img).astype(np.uint8)

    if not has_transparent_bg(arr):
        print(f"[{name}] white background detected, flood-filling ...")
        floodfill_remove_white(arr)
    else:
        print(f"[{name}] already transparent, keep alpha")

    out = Image.fromarray(arr, "RGBA")
    bbox = out.getbbox()  # 基于 alpha 的包围盒（getbbox 对 RGBA 用非零像素）
    if bbox:
        out = out.crop(bbox)
    # 统一尺寸：站立类统一高度；趴姿统一宽度（避免体型忽大忽小）
    w, h = out.size
    if name == "lie":
        new_h = max(1, round(h * 640 / w))
        out = out.resize((640, new_h), Image.LANCZOS)
    else:
        new_w = max(1, round(w * TARGET_H / h))
        out = out.resize((new_w, TARGET_H), Image.LANCZOS)
    dest_dir = os.path.join(OUT_DIR, rel_dir)
    os.makedirs(dest_dir, exist_ok=True)
    out.save(os.path.join(dest_dir, f"{name}.png"))
    print(f"[{os.path.join(rel_dir, name)}] -> {out.size[0]}x{out.size[1]}")


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    done = []
    for root, _dirs, files in os.walk(RAW_DIR):
        rel_dir = os.path.relpath(root, RAW_DIR)
        rel_dir = "" if rel_dir == "." else rel_dir
        for f in sorted(files):
            if not f.endswith(".png") or f.startswith("test_"):
                continue
            process(f[:-4], rel_dir)
            done.append(os.path.join(rel_dir, f[:-4]))
    print("processing done:", done)


if __name__ == "__main__":
    main()
