# -*- coding: utf-8 -*-
"""为 6 套穿搭批量生成 12 个动作立绘（共 72 张）

全部以该套穿搭的 idle.png 为底图做 images/edits 改图，保证脸/发型/服装一致。
产出到 assets/raw/outfits/<outfit>/<action>.png，再由 process_assets.py 抠图裁切。
"""
import base64
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

API_URL = "https://api.jiuzhan.top/v1/images/edits"
API_KEY = os.environ.get("PET_API_KEY", "")
if not API_KEY:
    raise SystemExit("请先设置环境变量 PET_API_KEY（画图 API Key），不要把 Key 写进代码")
MODEL = "gpt-image-2.6-flare-4k"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "assets", "raw")

OUTFITS = ["summer", "winter", "dress", "pajama", "maid", "lolita"]

KEEP = ("Keep her face, very long black hair, amber-brown eyes, chibi 2-head "
        "proportions, her exact same clothing and accessories, art style and "
        "transparent background exactly the same.")

ACTIONS = {
    "happy": ("Make her jumping with joy: both arms raised up, bright open-mouth smile, "
              "eyes curved happily, small sparkles around her. " + KEEP),
    "shy": ("Make her shy and blushing: both hands pressed to her cheeks, eyes looking "
            "down bashfully, a soft pink blush on her cheeks, steam puffs beside her head. "
            + KEEP),
    "wave": ("Make her waving hello with one hand raised at shoulder height, warm "
             "welcoming smile, other arm relaxed. " + KEEP),
    "angry": ("Make her angry and stomping: puffed cheeks, frowning eyebrows, an anime "
              "anger cross-vein mark above her head, one foot lifted mid-stomp, fists "
              "clenched at her sides. " + KEEP),
    "cry": ("Make her about to cry: big watery teary eyes with tears welling up and "
            "dripping down her cheeks, sad trembling pouting mouth, both hands raised "
            "rubbing her eyes. " + KEEP),
    "eat": ("Make her happily eating a skewer of three colorful dango dumplings: holding "
            "the skewer with both hands near her mouth, cheeks puffed with food, "
            "satisfied chewing expression, happy eyes. " + KEEP),
    "heart": ("Make her forming a big heart shape with both hands raised above her head, "
              "cheerful bright smile, small pink hearts floating around her. " + KEEP),
    "lie": ("Make her lying on her stomach completely relaxed, body horizontal: propped "
            "on her elbows with chin resting in her hands, lower legs kicked up behind "
            "her and swinging, content lazy smile, a small pillow under her elbows. "
            + KEEP),
    "read": ("Make her sitting cross-legged on the floor reading an open book held in "
             "both hands on her lap, gentle focused expression looking down at the book, "
             "a small stack of two books beside her. " + KEEP),
    "giggle": ("Make her giggling mischievously with one hand covering her mouth, eyes "
               "closed in happy upward-crescent shapes, shoulders raised slightly as if "
               "suppressing laughter. " + KEEP),
    "confused": ("Make her confused with her head tilted slightly to one side, one finger "
                 "touching her cheek, a big purple question mark floating beside her head, "
                 "puzzled curious expression. " + KEEP),
    "sleepy": ("Make her sleepy and dozing: eyes closed peacefully, both hands clasped "
               "beside her cheek, head tilted, a small drool bubble and floating 'Zzz' "
               "letters beside her. " + KEEP),
}


def edit_image(base_path: str, prompt: str, out_path: str, retry: int = 2) -> bool:
    if os.path.exists(out_path) and os.path.getsize(out_path) > 10000:
        return True
    rel = os.path.relpath(out_path, RAW)
    for attempt in range(retry + 1):
        try:
            with open(base_path, "rb") as f:
                files = {"image": (os.path.basename(base_path), f, "image/png")}
                data = {"model": MODEL, "prompt": prompt, "size": "1024x1024",
                        "n": "1", "background": "transparent"}
                resp = requests.post(
                    API_URL, headers={"Authorization": f"Bearer {API_KEY}"},
                    data=data, files=files, timeout=300)
            if resp.status_code != 200:
                print(f"[{rel}] HTTP {resp.status_code}: {resp.text[:120]}", flush=True)
                time.sleep(5)
                continue
            item = (resp.json().get("data") or [{}])[0]
            if item.get("b64_json"):
                content = base64.b64decode(item["b64_json"])
            elif item.get("url"):
                content = requests.get(item["url"], timeout=120).content
            else:
                print(f"[{rel}] no image", flush=True)
                time.sleep(5)
                continue
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            with open(out_path, "wb") as f:
                f.write(content)
            print(f"[{rel}] OK {len(content)//1024}KB", flush=True)
            return True
        except Exception as e:
            print(f"[{rel}] try{attempt+1} failed: {e}", flush=True)
            time.sleep(5)
    print(f"[{rel}] GIVE UP", flush=True)
    return False


def main():
    tasks = []
    for o in OUTFITS:
        base = os.path.join(RAW, "outfits", o, "idle.png")
        if not os.path.exists(base):
            print("base missing:", o)
            continue
        for a, prompt in ACTIONS.items():
            tasks.append((base, prompt, os.path.join(RAW, "outfits", o, f"{a}.png")))

    print(f"total tasks: {len(tasks)}", flush=True)
    failed = []
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(edit_image, b, p, o): o for b, p, o in tasks}
        done = 0
        for fut in as_completed(futs):
            done += 1
            if not fut.result():
                failed.append(futs[fut])
            if done % 6 == 0:
                print(f"--- progress {done}/{len(tasks)} ---", flush=True)

    print("=" * 40, flush=True)
    if failed:
        print("FAILED:", len(failed), flush=True)
        for f_ in failed:
            print("  ", os.path.relpath(f_, RAW), flush=True)
        sys.exit(1)
    print("ALL DONE", flush=True)


if __name__ == "__main__":
    main()
