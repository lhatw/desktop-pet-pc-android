# -*- coding: utf-8 -*-
"""批量生成扩充素材：全部走 images/edits 改图，保证人设一致

产出（raw 目录下）：
  outfits/<name>/idle.png   6 套新穿搭（summer 已由测试图提供）
  outfits/<name>/blink.png  每套穿搭的闭眼帧
  blink.png                 默认水手服闭眼帧
  walk2.png                 走路第二帧（反脚）
  angry/cry/eat/heart/lie/read/giggle/confused.png  8 个新动作
"""
import base64
import os
import shutil
import sys
import time

import requests

API_URL = "https://api.jiuzhan.top/v1/images/edits"
API_KEY = os.environ.get("PET_API_KEY", "")
if not API_KEY:
    raise SystemExit("请先设置环境变量 PET_API_KEY（画图 API Key），不要把 Key 写进代码")
MODEL = "gpt-image-2.6-flare-4k"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "assets", "raw")

KEEP = ("Keep her face, very long black hair, amber-brown eyes, chibi 2-head "
        "proportions, art style and transparent background exactly the same.")
KEEP_POSE = ("Keep her face, hair, standing pose with arms relaxed, gentle smile, "
             "clothing, chibi proportions and art style exactly the same.")

OUTFITS = {
    "summer": "casual summer clothes: a plain white T-shirt and light blue denim shorts, white sneakers",
    "winter": "cozy winter clothes: an oversized cream-white knitted sweater, a soft pink scarf around her neck, a dark gray pleated skirt, black tights and brown boots",
    "dress": "an elegant pure white one-piece dress with a flowing skirt below the knees and a thin ribbon belt, white sandals",
    "pajama": "soft pink cozy pajamas: long-sleeved button-up pajama top with tiny heart patterns and matching loose pajama pants, barefoot, hugging a small white pillow in her arms",
    "maid": "a classic black and white maid outfit: black dress with white apron, white lace headband, white wrist cuffs, black mary jane shoes",
    "lolita": "a sweet lolita dress: pastel pink dress with lots of white lace frills, a big ribbon bow at the chest, puffy sleeves, knee-high white socks with lace, pink shoes",
}

BLINK_PROMPT = ("Close her eyes in a natural gentle blink, both eyes fully closed "
                "with simple curved eyelash lines, nothing else changes. " + KEEP_POSE)

ACTIONS = {
    "angry": ("Make her angry and stomping: puffed cheeks, frowning eyebrows, an anime "
              "anger cross-vein mark above her head, one foot lifted mid-stomp, fists "
              "clenched at her sides. Keep the sailor uniform. " + KEEP),
    "cry": ("Make her about to cry: big watery teary eyes with tears welling up and "
            "dripping down her cheeks, sad trembling pouting mouth, both hands raised "
            "rubbing her eyes. Keep the sailor uniform. " + KEEP),
    "eat": ("Make her happily eating a skewer of three colorful dango dumplings: holding "
            "the skewer with both hands near her mouth, cheeks puffed with food, "
            "satisfied chewing expression, happy eyes. Keep the sailor uniform. " + KEEP),
    "heart": ("Make her forming a big heart shape with both hands raised above her head, "
              "cheerful bright smile, small pink hearts floating around her. "
              "Keep the sailor uniform. " + KEEP),
    "lie": ("Make her lying on her stomach completely relaxed, body horizontal: propped "
            "on her elbows with chin resting in her hands, lower legs kicked up behind "
            "her and swinging, content lazy smile, a small pillow under her elbows. "
            "Keep the sailor uniform. " + KEEP),
    "read": ("Make her sitting cross-legged on the floor reading an open book held in "
             "both hands on her lap, gentle focused expression looking down at the book, "
             "a small stack of two books beside her. Keep the sailor uniform. " + KEEP),
    "giggle": ("Make her giggling mischievously with one hand covering her mouth, eyes "
               "closed in happy upward-crescent shapes, shoulders raised slightly as if "
               "suppressing laughter. Keep the sailor uniform. " + KEEP),
    "confused": ("Make her confused with her head tilted slightly to one side, one finger "
                 "touching her cheek, a big purple question mark floating beside her head, "
                 "puzzled curious expression. Keep the sailor uniform. " + KEEP),
}

WALK2_PROMPT = ("Swap her walking stride: the leg that was forward moves back and the "
                "other leg steps forward, arms swung to opposite positions, keep the same "
                "side view, same direction, same pose height, face, hair, sailor uniform "
                "and art style exactly identical.")


def edit_image(base_path: str, prompt: str, out_path: str) -> bool:
    if os.path.exists(out_path) and os.path.getsize(out_path) > 10000:
        print(f"skip (exists): {os.path.relpath(out_path, RAW)}", flush=True)
        return True
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    rel = os.path.relpath(out_path, RAW)
    print(f"[{rel}] editing ...", flush=True)
    try:
        with open(base_path, "rb") as f:
            files = {"image": (os.path.basename(base_path), f, "image/png")}
            data = {"model": MODEL, "prompt": prompt, "size": "1024x1024",
                    "n": "1", "background": "transparent"}
            resp = requests.post(API_URL, headers={"Authorization": f"Bearer {API_KEY}"},
                                 data=data, files=files, timeout=300)
        if resp.status_code != 200:
            print(f"[{rel}] HTTP {resp.status_code}: {resp.text[:200]}", flush=True)
            return False
        item = (resp.json().get("data") or [{}])[0]
        if item.get("b64_json"):
            content = base64.b64decode(item["b64_json"])
        elif item.get("url"):
            content = requests.get(item["url"], timeout=120).content
        else:
            print(f"[{rel}] no image in response", flush=True)
            return False
        with open(out_path, "wb") as f:
            f.write(content)
        print(f"[{rel}] saved ({len(content)} bytes)", flush=True)
        return True
    except Exception as e:
        print(f"[{rel}] failed: {e}", flush=True)
        return False


def build_tasks():
    tasks = []
    idle = os.path.join(RAW, "idle.png")

    # 0) 把测试生成的 summer 图挪到正式位置
    test_summer = os.path.join(RAW, "test_edit_summer.png")
    summer_idle = os.path.join(RAW, "outfits", "summer", "idle.png")
    if os.path.exists(test_summer) and not os.path.exists(summer_idle):
        os.makedirs(os.path.dirname(summer_idle), exist_ok=True)
        shutil.move(test_summer, summer_idle)

    # 1) 六套穿搭 idle
    for name, desc in OUTFITS.items():
        out = os.path.join(RAW, "outfits", name, "idle.png")
        prompt = f"Change only her outfit into {desc}. " + KEEP + \
                 " Keep her standing pose with arms relaxed and gentle smile unchanged."
        tasks.append((idle, prompt, out))

    # 2) 每套穿搭 + 默认水手服的 blink
    tasks.append((idle, BLINK_PROMPT, os.path.join(RAW, "blink.png")))
    for name in OUTFITS:
        base = os.path.join(RAW, "outfits", name, "idle.png")
        out = os.path.join(RAW, "outfits", name, "blink.png")
        tasks.append((base, BLINK_PROMPT, out))

    # 3) 八个新动作
    for name, prompt in ACTIONS.items():
        tasks.append((idle, prompt, os.path.join(RAW, f"{name}.png")))

    # 4) 走路第二帧
    tasks.append((os.path.join(RAW, "walk.png"), WALK2_PROMPT,
                  os.path.join(RAW, "walk2.png")))
    return tasks


def main():
    tasks = build_tasks()
    only = sys.argv[1:]
    if only:
        tasks = [t for t in tasks if any(k in t[2] for k in only)]
    failed = []
    for base, prompt, out in tasks:
        if not os.path.exists(base):
            print(f"base missing, skip: {base}")
            failed.append(out)
            continue
        if not edit_image(base, prompt, out):
            failed.append(out)
        time.sleep(1.5)
    print("=" * 40)
    if failed:
        print("FAILED:")
        for f_ in failed:
            print("  ", os.path.relpath(f_, RAW))
        sys.exit(1)
    print("all done!")


if __name__ == "__main__":
    main()
