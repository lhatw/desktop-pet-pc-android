# -*- coding: utf-8 -*-
"""好感度系统 v2 —— 5 档 + 心情系统，好感可增可减（与安卓端同步）

提升很难：每日收益有上限、单次收益小、档位门槛高；
扣分项多：冷落 / 连戳 / 中止番茄钟 / 清聊天 / 删记忆。
心情 -100（很生气）~ 100（超开心），影响好感增减幅度与台词。

存档兼容：v1 旧档数值直接沿用，套用新档位（不重置）；
首次以 v2 格式保存前会把旧档备份为 affinity_v1_backup.json。
"""
import json
import os
import time

TIERS = [
    (0, "初识"),
    (250, "熟悉"),
    (800, "亲近"),
    (2000, "喜欢"),
    (5000, "独占"),
]

CALL_NAMES = ["同学", "你", "笨蛋", "亲爱的", "我的"]

DAILY_CAP = 40      # 每天最多涨 40 点
NEGLECT_HIT = 5     # 每冷落一整天扣 5 点
SAVE_VERSION = 2


class Affinity:
    def __init__(self, path: str):
        self.path = path
        self.points = 0
        self.interactions = 0
        self.mood = 0
        self.first_seen = time.time()
        self.last_touch = time.time()
        self.last_mood_tick = time.time()
        self.last_neglect_days = 0
        self.day_key = ""
        self.gained_today = 0
        self._load()
        self._roll_day()

    # ---------- 存档 ----------

    def _backup_v1(self, d: dict):
        """首次迁移：v1 旧档（无 version 字段）备份一份"""
        if d.get("version") == SAVE_VERSION:
            return
        try:
            bak = os.path.join(os.path.dirname(self.path), "affinity_v1_backup.json")
            if not os.path.exists(bak) and os.path.exists(self.path):
                with open(self.path, "r", encoding="utf-8") as f:
                    with open(bak, "w", encoding="utf-8") as g:
                        g.write(f.read())
        except Exception:
            pass

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            return
        self._backup_v1(d)
        self.points = int(d.get("points", 0))
        self.interactions = int(d.get("interactions", 0))
        self.mood = max(-100, min(100, int(d.get("mood", 0))))
        self.first_seen = float(d.get("first_seen", time.time()))
        self.last_touch = float(d.get("last_touch", time.time()))
        self.last_mood_tick = float(d.get("last_mood_tick", time.time()))
        self.last_neglect_days = int(d.get("last_neglect_days", 0))
        self.day_key = d.get("day_key", "")
        self.gained_today = int(d.get("gained_today", 0))

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump({
                    "version": SAVE_VERSION,
                    "points": self.points,
                    "interactions": self.interactions,
                    "mood": self.mood,
                    "first_seen": self.first_seen,
                    "last_touch": self.last_touch,
                    "last_mood_tick": self.last_mood_tick,
                    "last_neglect_days": self.last_neglect_days,
                    "day_key": self.day_key,
                    "gained_today": self.gained_today,
                }, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def reset(self):
        """手动重置好感度"""
        self.points = 0
        self.interactions = 0
        self.mood = 0
        self.last_touch = time.time()
        self.last_mood_tick = time.time()
        self.last_neglect_days = 0
        self.gained_today = 0
        self.save()

    def _roll_day(self):
        today = time.strftime("%Y%m%d")
        if today != self.day_key:
            self.day_key = today
            self.gained_today = 0

    # ---------- 好感增减 ----------

    def add(self, base: int, reason: str = ""):
        """正向互动：单次收益小、每日有上限、心情好才有加成"""
        self.interactions += 1
        self.last_touch = time.time()
        self.last_neglect_days = 0
        self._roll_day()
        if self.gained_today >= DAILY_CAP:
            self.save()
            return 0
        gain = max(1, round(base * (1 + self.mood / 250)))
        gain = min(gain, DAILY_CAP - self.gained_today)
        self.gained_today += gain
        self.points += gain
        self.save()
        return gain

    def subtract(self, base: int):
        """负向互动：好感下降（最低 0），不受每日上限限制"""
        self.last_touch = time.time()
        self.last_neglect_days = 0
        self.points = max(0, self.points - base)
        self.save()

    def bump_mood(self, delta: int):
        self.mood = max(-100, min(100, self.mood + delta))
        self.save()

    # ---------- 心情 ----------

    def mood_band(self) -> int:
        """心情分档：2 开心 / 1 不错 / 0 平静 / -1 有点小情绪 / -2 很生气"""
        if self.mood >= 40:
            return 2
        if self.mood >= 10:
            return 1
        if self.mood > -40:
            return 0
        if self.mood > -70:
            return -1
        return -2

    def mood_label(self) -> str:
        return {2: "开心", 1: "不错", 0: "平静", -1: "有点小情绪", -2: "很生气"}[self.mood_band()]

    def decay_mood(self):
        """心情随时间回落：向 0 缓慢回归；冷落 2 小时以上继续走低（最低 -60）；
        每满一整天没互动扣 NEGLECT_HIT 点好感。内部按分钟节流，可高频调用。"""
        now = time.time()
        dt = now - self.last_mood_tick
        if dt < 60:
            return
        self.last_mood_tick = now
        minutes = min(10, int(dt // 60))
        if self.mood > 0:
            self.mood = max(0, self.mood - minutes)
        else:
            self.mood = min(0, self.mood + minutes)
        if now - self.last_touch > 7200:
            self.mood = max(-60, self.mood - minutes)
        # 冷落扣分：每满一整天没互动扣 5 点好感
        idle_days = int((now - self.last_touch) // 86400)
        if idle_days > self.last_neglect_days and idle_days >= 1:
            self.last_neglect_days = idle_days
            self.points = max(0, self.points - NEGLECT_HIT)
        self.save()

    def tick_companion(self) -> int:
        """安静陪伴：1 小时没互动视为陪伴时长，给少量分（受每日上限管着）"""
        now = time.time()
        if now - self.last_touch < 3600:
            return 0
        self.last_touch = now - 1800   # 拨回半小时前，让下个小时还能再给
        self._roll_day()
        if self.gained_today >= DAILY_CAP:
            return 0
        self.gained_today += 2
        self.points += 2
        self.save()
        return 2

    # ---------- 档位 ----------

    def tier(self) -> int:
        idx = 0
        for i, (need, _name) in enumerate(TIERS):
            if self.points >= need:
                idx = i
        return idx

    def tier_name(self) -> str:
        return TIERS[self.tier()][1]

    def call_name(self) -> str:
        return CALL_NAMES[self.tier()]

    def progress(self):
        """返回 (当前档内进度 0~1, 距下一档还需分数, 下一档名)"""
        t = self.tier()
        if t >= len(TIERS) - 1:
            return 1.0, 0, "已满"
        cur_need = TIERS[t][0]
        next_need, next_name = TIERS[t + 1]
        span = next_need - cur_need
        p = (self.points - cur_need) / span if span > 0 else 1.0
        return max(0.0, min(1.0, p)), max(0, next_need - self.points), next_name

    def summary(self) -> str:
        p, need, nxt = self.progress()
        bar_n = int(p * 10)
        bar = "█" * bar_n + "░" * (10 - bar_n)
        mood_part = f"心情：{self.mood_label()}"
        if need == 0:
            return f"好感度 {self.points}｜{self.tier_name()}｜{mood_part}｜{bar} 已是最高档"
        return f"好感度 {self.points}｜{self.tier_name()}｜{mood_part}｜{bar} 距「{nxt}」还差 {need}"
