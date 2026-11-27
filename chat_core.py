# -*- coding: utf-8 -*-
"""AI 对话核心 —— 与安卓端 ChatEngine/LlmClient/MemoryStore 同构

  LlmClient    OpenAI 兼容客户端（/chat/completions 与 /embeddings），同步阻塞，须在子线程调用
  MemoryStore  长期记忆：自动整理 / 关键词+可选向量 RRF 召回 / 生命周期 / 手动维护
  ChatEngine   人设 + 好感度 + 记忆注入，历史持久化，每 N 轮触发长期记忆整理
"""
import json
import math
import os
import threading
import time

import requests
from PyQt5.QtCore import QObject, pyqtSignal

from affinity import Affinity

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
PET_NAME = "小雪"


# ================= OpenAI 兼容客户端 =================

class LlmClient:
    def __init__(self, cfg: dict):
        """cfg 即 config.json 的 llm 槽"""
        self.cfg = cfg or {}

    class Error(Exception):
        pass

    def _post(self, url: str, api_key: str, body: dict, read_timeout: int) -> dict:
        try:
            r = requests.post(
                url,
                headers={"Authorization": f"Bearer {api_key}",
                         "Content-Type": "application/json"},
                data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                timeout=(15, read_timeout),
            )
        except Exception as e:
            raise LlmClient.Error(f"网络错误：{e}")
        text = r.text or ""
        if r.status_code != 200:
            raise LlmClient.Error(f"HTTP {r.status_code}：{text[:200]}")
        try:
            return r.json()
        except Exception:
            raise LlmClient.Error(f"返回格式异常：{text[:200]}")

    def _chat_url(self) -> str:
        b = (self.cfg.get("base_url") or "").strip().rstrip("/")
        return b if b.endswith("/chat/completions") else f"{b}/chat/completions"

    def chat(self, messages, max_tokens: int = 400) -> str:
        """messages: [(role, content), ...]，返回回复文本"""
        resp = self._post(self._chat_url(), self.cfg.get("api_key", ""), {
            "model": self.cfg.get("model", ""),
            "messages": [{"role": role, "content": content} for role, content in messages],
            "max_tokens": max_tokens,
            "stream": False,
        }, 60)
        try:
            return resp["choices"][0]["message"]["content"].strip()
        except Exception:
            raise LlmClient.Error(f"返回缺少回复内容：{json.dumps(resp, ensure_ascii=False)[:200]}")

    def embed(self, text: str):
        """语义向量；未启用/失败返回 None（调用方降级为关键词召回）"""
        if not self.cfg.get("emb_enabled") or not self.cfg.get("emb_api_key"):
            return None
        try:
            b = (self.cfg.get("emb_base_url") or "").strip().rstrip("/")
            resp = self._post(f"{b}/embeddings", self.cfg.get("emb_api_key", ""), {
                "model": self.cfg.get("emb_model", ""),
                "input": text,
            }, 30)
            arr = resp["data"][0]["embedding"]
            return [float(x) for x in arr]
        except Exception:
            return None

    def test_connection(self):
        """测试连接：成功返回 None，失败返回错误信息"""
        try:
            self.chat([("user", "你好")], 8)
            return None
        except Exception as e:
            return str(e)


# ================= 长期记忆 =================

class MemoryStore:
    ARCHIVE_BELOW = 0.15    # 强度低于此值自动归档（保留原文，不再召回）
    DECAY_PER_DAY = 0.02    # 每天未访问衰减
    REINFORCE = 0.15        # 被召回时的强化

    class Item:
        def __init__(self, id, text, created_at, last_access=None, strength=1.0,
                     archived=False, vector=None):
            self.id = id
            self.text = text
            self.created_at = created_at
            self.last_access = last_access if last_access is not None else created_at
            self.strength = strength
            self.archived = archived
            self.vector = vector

    def __init__(self, path: str):
        self.path = path
        self._items = []
        self._lock = threading.Lock()
        self._load()

    # ---------- 持久化 ----------

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                d = json.load(f)
            for o in d.get("items", []):
                self._items.append(MemoryStore.Item(
                    o["id"], o["text"], o["created_at"],
                    o.get("last_access", o["created_at"]),
                    o.get("strength", 1.0), o.get("archived", False),
                    o.get("vector")))
        except Exception:
            pass

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump({"items": [{
                    "id": it.id, "text": it.text,
                    "created_at": it.created_at, "last_access": it.last_access,
                    "strength": it.strength, "archived": it.archived,
                    **({"vector": it.vector} if it.vector else {}),
                } for it in self._items]}, f, ensure_ascii=False)
        except Exception:
            pass

    # ---------- 生命周期 ----------

    def _decay(self, now: float):
        changed = False
        for it in self._items:
            if it.archived:
                continue
            days = (now - it.last_access) / 86400
            if days >= 1:
                it.strength -= self.DECAY_PER_DAY * days
                it.last_access = now - (now - it.last_access) % 86400  # 记录已衰减到当天
                if it.strength < self.ARCHIVE_BELOW:
                    it.archived = True
                changed = True
        if changed:
            self._save()

    # ---------- 关键词 ----------

    @staticmethod
    def _grams(s: str):
        t = "".join(c for c in s.lower() if c.isalnum())
        g = set()
        for i in range(len(t)):
            g.add(t[i])
            if i + 1 < len(t):
                g.add(t[i:i + 2])
        return g

    @classmethod
    def _keyword_score(cls, query_g, item):
        if not query_g:
            return 0.0
        g = cls._grams(item.text)
        return sum(1 for x in query_g if x in g) / len(query_g)

    @staticmethod
    def _cosine(a, b):
        n = min(len(a), len(b))
        if n == 0:
            return 0.0
        dot = sum(a[i] * b[i] for i in range(n))
        na = math.sqrt(sum(x * x for x in a))
        nb = math.sqrt(sum(x * x for x in b))
        return dot / (na * nb) if na > 0 and nb > 0 else 0.0

    # ---------- 召回 ----------

    def recall(self, query: str, k: int, llm: LlmClient = None):
        """关键词 + 可选向量 RRF 融合，返回 topK；被召回的记忆访问强化。须在子线程调用。"""
        with self._lock:
            now = time.time()
            self._decay(now)
            candidates = [it for it in self._items if not it.archived]
            if not candidates or k <= 0:
                return []

            qg = self._grams(query)
            kw = [self._keyword_score(qg, it) for it in candidates]
            qv = llm.embed(query) if llm else None
            vec = ([self._cosine(qv, it.vector) if it.vector else 0.0 for it in candidates]
                   if qv is not None else None)

            def ranks(scores):
                order = sorted(range(len(scores)), key=lambda i: -scores[i])
                r = [0] * len(scores)
                for rank, idx in enumerate(order):
                    r[idx] = rank
                return r

            rk = ranks(kw)
            rv = ranks(vec) if vec is not None else None
            fused = []
            for i in range(len(candidates)):
                s = 1.0 / (60 + rk[i]) + (1.0 / (60 + rv[i]) if rv is not None else 0.0)
                # 完全无关键词重叠且无向量时给很低的底分，避免强行召回无关记忆
                fused.append(0.0 if (kw[i] <= 0 and vec is None) else s)
            top = sorted(range(len(fused)), key=lambda i: -fused[i])[:k]
            result = [candidates[i] for i in top if fused[i] > 0]
            for it in result:
                it.strength = min(1.5, it.strength + self.REINFORCE)
                it.last_access = now
            if result:
                self._save()
            return result

    # ---------- 写入 ----------

    def add(self, text: str, llm: LlmClient = None):
        """添加一条记忆（手动或自动总结）。emb 启用时顺带算向量。"""
        t = text.strip()
        if not t:
            raise ValueError("记忆内容不能为空")
        with self._lock:
            now = time.time()
            item = MemoryStore.Item(
                int(now * 1000) % 1000000000000 + len(self._items),
                t, now, vector=llm.embed(t) if llm else None)
            self._items.append(item)
            self._save()
            return item

    def summarize(self, llm: LlmClient, convo) -> int:
        """让 LLM 把一段对话整理成长期记忆（逐条提取用户事实）。返回新增条数。"""
        if not convo:
            return 0
        text = "\n".join(("用户" if role == "user" else PET_NAME) + "：" + content
                         for role, content in convo)
        prompt = (
            "请把下面的对话整理成长期记忆，供以后陪伴用户时回忆。要求：\n"
            "1. 逐条提取关于用户的事实（昵称、生日、喜好、习惯、约定、计划、正在做的事、情绪状态），禁止遗漏；\n"
            "2. 也记录用户与小雪之间的重要互动和约定；\n"
            "3. 每行一条，最多 8 条，每条一句话，不要编号不要解释；\n"
            "4. 如果对话里没有值得长期记住的内容，只输出「无」。\n"
            f"对话：\n{text}"
        )
        out = llm.chat([
            ("system", "你是记忆整理助手，只输出记忆条目。"),
            ("user", prompt),
        ], 800)
        lines = []
        for line in out.splitlines():
            line = line.strip().lstrip("-•*·").strip()
            if line and len(line) > 3 and line != "无" and not line.startswith("没有"):
                lines.append(line)
        for line in lines:
            self.add(line, llm)
        return len(lines)

    # ---------- 维护 ----------

    def list(self):
        """按创建时间倒序"""
        with self._lock:
            return sorted(self._items, key=lambda it: -it.created_at)

    def delete(self, item_id) -> bool:
        with self._lock:
            before = len(self._items)
            self._items = [it for it in self._items if it.id != item_id]
            ok = len(self._items) < before
            if ok:
                self._save()
            return ok

    def clear(self):
        with self._lock:
            self._items.clear()
            self._save()

    def count(self) -> int:
        with self._lock:
            return len(self._items)


# ================= 聊天引擎 =================

class AskJob(QObject):
    """一次提问的回调载体：信号自动从工作线程排队回主线程"""
    done = pyqtSignal(object, object)   # 成功 (reply, None)；失败 (None, errorMessage)


class ChatEngine(QObject):
    WINDOW = 20     # 发送给模型的最近消息条数
    KEEP = 200      # 本地历史保留上限

    def __init__(self, cfg: dict, affinity: Affinity, memory: MemoryStore):
        super().__init__()
        self.cfg = cfg                      # config.json 的 llm 槽
        self.affinity = affinity
        self.memory = memory
        self.llm = LlmClient(cfg)
        self.history = []                   # [(role, content), ...]
        self.turns_since_summary = 0
        self._load_history()

    # ---------- 状态 ----------

    def is_ready(self) -> bool:
        return bool(self.cfg.get("enabled") and (self.cfg.get("api_key") or "").strip())

    # ---------- 历史 ----------

    def _history_path(self) -> str:
        return os.path.join(DATA_DIR, "chat_history.json")

    def _load_history(self):
        try:
            with open(self._history_path(), "r", encoding="utf-8") as f:
                self.history = [(m["role"], m["content"]) for m in json.load(f).get("history", [])]
        except Exception:
            self.history = []

    def _save_history(self):
        try:
            while len(self.history) > self.KEEP:
                self.history.pop(0)
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(self._history_path(), "w", encoding="utf-8") as f:
                json.dump({"history": [{"role": r, "content": c} for r, c in self.history]},
                          f, ensure_ascii=False)
        except Exception:
            pass

    def clear_history(self):
        self.history.clear()
        self._save_history()
        self.affinity.subtract(5)       # 聊天记录说删就删，好感倒扣
        self.affinity.bump_mood(-4)

    # ---------- 人设 ----------

    def _build_system(self, recalled) -> str:
        sb = []
        sb.append(f"你是「{PET_NAME}」，住在用户电脑桌面上的桌宠女孩。性格傲娇、嘴硬心软、带一点点占有欲，")
        sb.append("说话简短口语化，每次回答一到两句话，像亲密伴侣一样自然，不要书面腔，不要说教。")
        sb.append(f"当前对用户的称呼是「{self.affinity.call_name()}」。")
        sb.append(f"你现在的心情是「{self.affinity.mood_label()}」："
                  "心情好时更黏人更甜，心情差时傲娇带刺，回答要符合当前心情。")
        sb.append("用户没要求时不要主动提自己是 AI。")
        if recalled:
            sb.append("\n\n以下是你记得的关于用户的往事，回答相关话题时自然带出，不要生硬背诵：")
            for m in recalled:
                sb.append(f"\n- {m.text}")
        return "".join(sb)

    # ---------- 提问 ----------

    def ask(self, text: str) -> AskJob:
        """异步提问：立即返回 AskJob，完成后发 done(reply, err) 信号（主线程）"""
        job = AskJob()
        text = (text or "").strip()
        if not text:
            return job
        if not self.is_ready():
            job.done.emit(None, "还没给我接上大脑哦：去设置里开启 AI 对话并填 API Key")
            return job

        def worker():
            try:
                recalled = []
                if self.cfg.get("memory_enabled", True):
                    k = int(self.cfg.get("recall_k", 3))
                    recalled = self.memory.recall(text, k, self.llm)
                messages = [("system", self._build_system(recalled))]
                messages += self.history[-self.WINDOW:]
                messages.append(("user", text))
                reply = self.llm.chat(messages)

                self.history += [("user", text), ("assistant", reply)]
                self._save_history()

                # 每 N 轮把近期对话整理成长期记忆（失败不影响对话）
                self.turns_since_summary += 1
                every = max(2, int(self.cfg.get("summary_every", 8)))
                if self.cfg.get("memory_enabled", True) and self.turns_since_summary >= every:
                    self.turns_since_summary = 0
                    try:
                        self.memory.summarize(self.llm, self.history[-self.WINDOW:])
                    except Exception:
                        pass

                self.affinity.add(2)            # 聊得开心，好感+心情都涨
                self.affinity.bump_mood(6)
                job.done.emit(reply, None)
            except Exception as e:
                self.affinity.bump_mood(-3)     # 聊崩了她会郁闷
                job.done.emit(None, str(e))

        threading.Thread(target=worker, daemon=True, name="llm-chat").start()
        return job
