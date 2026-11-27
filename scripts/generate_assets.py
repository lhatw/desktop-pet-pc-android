# -*- coding: utf-8 -*-
"""生成桌宠 Q 版角色素材（调用 jiuzhan.top 生图 API）"""
import base64
import json
import os
import sys
import time

import requests

API_URL = "https://api.jiuzhan.top/v1/images/generations"
API_KEY = os.environ.get("PET_API_KEY", "")
if not API_KEY:
    raise SystemExit("请先设置环境变量 PET_API_KEY（画图 API Key），不要把 Key 写进代码")
MODEL = "gpt-image-2.6-flare-4k"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.path.join(ROOT, "assets", "raw")
os.makedirs(RAW_DIR, exist_ok=True)

# 保持角色一致的固定设定
CHARACTER = (
    "chibi anime style desktop pet character sticker, a cute girl with very long "
    "flowing black hair, straight bangs and long side bangs, big amber-brown eyes, "
    "wearing a white short-sleeved sailor school uniform (seifuku) with dark navy "
    "sailor collar, dark navy pleated mini skirt, white socks and black shoes, "
    "2-head-tall chibi proportions, soft cel shading, clean thick anime outlines, "
    "kawaii aesthetic, full body visible, centered composition, isolated on a pure "
    "solid white background, no text, no watermark, no shadow on ground"
)

POSES = {
    "idle": "standing straight with arms relaxed at her sides, gentle closed-mouth smile, calm expression",
    "happy": "big happy open-mouth smile, sparkling eyes, both arms raised up in a cheering pose, tiny confetti hearts around her",
    "shy": "deeply blushing face, puffed cheeks, embarrassed flustered angry pout, steam puff above head, hands pressed on her cheeks, flailing",
    "sleepy": "sleeping peacefully with eyes closed, head tilted slightly, small floating 'Z z z' letters above her head, hands clasped like praying under her cheek",
    "wave": "cheerfully waving one hand up high saying hello, bright smile, other hand relaxed, the sailor neckerchief ribbon on her chest is dark navy blue, the pleated skirt is dark navy blue",
    "walk": "cute walking pose in side view, mid-stride, one foot forward, swinging arms, cheerful soft smile",
}


def gen_one(name: str, action: str) -> bool:
    prompt = f"{CHARACTER}, {action}"
    payload = {
        "model": MODEL,
        "prompt": prompt,
        "size": "1024x1024",
        "n": 1,
        "background": "transparent",
    }
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
    }

    print(f"[{name}] generating ...", flush=True)
    try:
        resp = requests.post(API_URL, headers=headers, data=json.dumps(payload), timeout=300)
        if resp.status_code != 200:
            # 某些中转不支持 background 参数，去掉重试
            print(f"[{name}] HTTP {resp.status_code}: {resp.text[:200]}; retry without background param")
            payload.pop("background", None)
            resp = requests.post(API_URL, headers=headers, data=json.dumps(payload), timeout=300)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        print(f"[{name}] request failed: {e}")
        return False

    item = (data.get("data") or [{}])[0]
    out_path = os.path.join(RAW_DIR, f"{name}.png")
    try:
        if item.get("b64_json"):
            img = base64.b64decode(item["b64_json"])
            with open(out_path, "wb") as f:
                f.write(img)
        elif item.get("url"):
            img = requests.get(item["url"], timeout=120).content
            with open(out_path, "wb") as f:
                f.write(img)
        else:
            print(f"[{name}] unexpected response keys: {list(item.keys())} -> {json.dumps(data)[:300]}")
            return False
    except Exception as e:
        print(f"[{name}] save failed: {e}")
        return False

    print(f"[{name}] saved -> {out_path} ({os.path.getsize(out_path)} bytes)")
    return True


def main():
    only = sys.argv[1:] if len(sys.argv) > 1 else list(POSES.keys())
    failed = []
    for name in only:
        if name not in POSES:
            print(f"skip unknown pose: {name}")
            continue
        out_path = os.path.join(RAW_DIR, f"{name}.png")
        if os.path.exists(out_path) and os.path.getsize(out_path) > 10000:
            print(f"[{name}] exists, skip (delete it to regenerate)")
            continue
        ok = gen_one(name, POSES[name])
        if not ok:
            failed.append(name)
        time.sleep(2)
    if failed:
        print("FAILED:", ", ".join(failed))
        sys.exit(1)
    print("all done!")


if __name__ == "__main__":
    main()
