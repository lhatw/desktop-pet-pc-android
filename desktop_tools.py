# -*- coding: utf-8 -*-
"""桌面小工具：番茄钟 / 待办清单（整点报时在主程序用定时器实现）"""
import json
import os
import time


class Pomodoro:
    def __init__(self):
        self.active = False
        self.total = 0          # 秒
        self.end_ts = 0.0
        self.state = "idle"     # idle / work / break

    def start(self, minutes: int):
        self.total = int(minutes * 60)
        self.end_ts = time.time() + self.total
        self.active = True
        self.state = "work"

    def stop(self):
        self.active = False
        self.state = "idle"
        self.end_ts = 0.0

    def remaining(self) -> int:
        if not self.active:
            return 0
        return max(0, int(self.end_ts - time.time()))

    def progress(self) -> float:
        if not self.active or self.total <= 0:
            return 0.0
        return max(0.0, min(1.0, 1 - self.remaining() / self.total))

    def done(self) -> bool:
        return self.active and time.time() >= self.end_ts


def fmt_clock(sec: int) -> str:
    m, s = divmod(max(0, sec), 60)
    return f"{m:02d}:{s:02d}"


class TodoStore:
    def __init__(self, path: str):
        self.path = path
        self.items = []
        self.load()

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                self.items = json.load(f).get("items", [])
        except Exception:
            self.items = []

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump({"items": self.items}, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def add(self, text: str):
        text = (text or "").strip()
        if not text:
            return False
        self.items.append({"text": text, "done": False})
        self.save()
        return True

    def toggle(self, index: int):
        if 0 <= index < len(self.items):
            self.items[index]["done"] = not self.items[index]["done"]
            self.save()

    def remove(self, index: int):
        if 0 <= index < len(self.items):
            self.items.pop(index)
            self.save()

    def pending(self):
        return [i for i, it in enumerate(self.items) if not it["done"]]

    def brief(self) -> str:
        """一行摘要，放进气泡"""
        if not self.items:
            return "待办清单是空的哦，要不要加一条？"
        undone = [it["text"] for it in self.items if not it["done"]]
        done_n = len(self.items) - len(undone)
        if not undone:
            return f"全部完成啦！{done_n} 项都做完了，你好厉害～"
        head = "、".join(undone[:3])
        more = f" 等 {len(undone)} 项" if len(undone) > 3 else ""
        return f"还没做完：{head}{more}（已完成 {done_n} 项）"

    def full_text(self) -> str:
        if not self.items:
            return "（空）"
        lines = []
        for i, it in enumerate(self.items):
            mark = "✓" if it["done"] else "○"
            lines.append(f"{i + 1}. {mark} {it['text']}")
        return "\n".join(lines)
