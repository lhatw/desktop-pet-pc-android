# -*- coding: utf-8 -*-
"""
小何炫桌宠 v3 —— 伪 Live2D 骨架 + 语音 + 好感度 + 桌面小工具

分层：
  rig.py             伪 Live2D 骨架（呼吸/歪头/飘发/眨眼/口型）
  tts.py             Breeze TTS 合成与播放，口型由音频包络驱动
  affinity.py        5 档好感度 + 心情系统（v2，可增可减）
  desktop_tools.py   番茄钟 / 待办清单
  chat_core.py       AI 对话引擎 / OpenAI 兼容客户端 / 长期记忆
"""
import json
import math
import os
import random
import sys
import threading
import time
from datetime import datetime

from PyQt5.QtCore import Qt, QTimer, QObject, QSharedMemory, pyqtSignal
from PyQt5.QtGui import QPainter, QPixmap, QIcon, QTransform, QPainterPath, QColor, QFont
from PyQt5.QtWidgets import (QApplication, QWidget, QLabel, QMenu, QAction,
                             QSystemTrayIcon, QInputDialog, QMessageBox, QDialog,
                             QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton,
                             QSlider, QSpinBox, QCheckBox, QComboBox, QScrollArea,
                             QGroupBox, QDialogButtonBox, QFrame, QListWidget,
                             QListWidgetItem)

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ASSET_DIR = os.path.join(APP_DIR, "assets")
RIG_DIR = os.path.join(ASSET_DIR, "rig")
DATA_DIR = os.path.join(APP_DIR, "data")
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
APP_NAME = "XuanDesktopPet"
APP_VERSION = "2.0.0-pc"

sys.path.insert(0, APP_DIR)
from lines import LINES, TIER_LINES, period_of          # noqa: E402
from rig import Rig                                      # noqa: E402
from tts import TTSEngine                                # noqa: E402
from affinity import Affinity                            # noqa: E402
from desktop_tools import Pomodoro, TodoStore, fmt_clock  # noqa: E402
from chat_core import ChatEngine, MemoryStore, LlmClient  # noqa: E402

SIZES = {"小": 0.33, "中": 0.45, "大": 0.60}
SIZE_PCTS = {"小": 33, "中": 45, "大": 60}   # 小/中/大预设百分比（滑杆可自由调，无上限）
BUBBLE_POS_LABELS = {"top": "头顶", "bottom": "脚下", "left": "左侧", "right": "右侧"}
BASE_H = 600
HEAD_RATIO = 0.40
IDLE_SLEEP_AFTER = 120

OUTFITS = {
    "uniform": "水手服",
    "summer": "夏季私服",
    "winter": "冬季毛衣",
    "dress": "白色连衣裙",
    "pajama": "家居睡衣",
    "maid": "女仆装",
    "lolita": "洛丽塔",
}

ACTION_POOL = {
    "walk":     (2.0,  "walk",     14),
    "eat":      (5.0,  "eat",       8),
    "read":     (10.0, "read",      8),
    "lie":      (10.0, "lie",       8),
    "giggle":   (2.8,  "giggle",    8),
    "confused": (3.2,  "confused",  8),
    "heart":    (3.2,  "heart",     6),
    "angry":    (3.2,  "angry",     4),
    "cry":      (3.6,  "cry",       4),
    "murmur":   (0.0,  "idle",     20),
    "none":     (0.0,  "",         12),
}

DEFAULT_TTS = {
    "enabled": True,
    "base_url": "https://api.breeze.blue/v1",
    "api_key": "",
    "voice_id": "",
    "model": "breeze-tts-2",
    "language": "zh",
    "speed": 0.95,
    "volume": 1.0,
    "instructions": "温柔、亲近、带一点撒娇的语气，语速稍慢，句尾自然收住。",
}


def deep_merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config() -> dict:
    cfg = {
        "size": "中", "x": None, "y": None, "autostart": False,
        "outfit": "uniform", "tts": dict(DEFAULT_TTS),
        "tools": {"hourly_chime": True},
        # AI 对话（OpenAI 兼容）+ 长期记忆
        "llm": {"enabled": False, "base_url": "https://api.deepseek.com/v1", "api_key": "",
                "model": "deepseek-chat",
                "memory_enabled": True, "recall_k": 3, "summary_every": 8,
                "emb_enabled": False, "emb_base_url": "", "emb_api_key": "", "emb_model": "",
                "schemes": []},
        "bubble_pos": "top",
        "size_pct": 45,
    }
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = deep_merge(cfg, json.load(f))
    except Exception:
        pass
    return cfg


def save_config(cfg: dict):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def get_autostart_cmd() -> str:
    py = sys.executable
    pyw = py.replace("python.exe", "pythonw.exe")
    exe = pyw if os.path.exists(pyw) else py
    return f'"{exe}" "{os.path.join(APP_DIR, "desktop_pet.py")}"'


def autostart_enabled() -> bool:
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                             winreg.KEY_READ)
        winreg.QueryValueEx(key, APP_NAME)
        return True
    except Exception:
        return False


def set_autostart(on: bool):
    import winreg
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                         r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                         winreg.KEY_SET_VALUE)
    if on:
        winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, get_autostart_cmd())
    else:
        try:
            winreg.DeleteValue(key, APP_NAME)
        except FileNotFoundError:
            pass
    winreg.CloseKey(key)


class Bubble(QLabel):
    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWordWrap(True)
        self.setMaximumWidth(340)
        self.setStyleSheet(
            "QLabel { background: rgba(255,255,255,238); color: #4a3b52;"
            " border: 2px solid #d88bb0; border-radius: 12px;"
            " padding: 8px 12px; font-family: 'Microsoft YaHei'; font-size: 13px; }")
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

    def say(self, text: str, px: int, py: int, pw: int, ph: int, geo, ms: int = 4000,
            pos: str = "top"):
        """四向气泡（头上/脚下/左/右），贴边时自动换到能放下的方向"""
        self.setText(text)
        self.adjustSize()
        w, h = self.width(), self.height()
        margin = 6

        def fits(x, y):
            return (geo.left() + margin <= x and x + w <= geo.right() - margin
                    and geo.top() + margin <= y and y + h <= geo.bottom() - margin)

        cand = {
            "top": (px + pw // 2 - w // 2, py - h - 8),
            "bottom": (px + pw // 2 - w // 2, py + ph + 8),
            "left": (px - w - 8, py + ph // 2 - h // 2),
            "right": (px + pw + 8, py + ph // 2 - h // 2),
        }
        opposite = {"top": "bottom", "bottom": "top", "left": "right", "right": "left"}
        order = [pos, opposite.get(pos, "top"), "top", "bottom", "right", "left"]
        x, y = cand[order[0]]
        if not fits(x, y):
            for p in order[1:]:
                x, y = cand[p]
                if fits(x, y):
                    break
        # 最后贴边钳制，保证不出屏
        x = max(geo.left() + margin, min(x, geo.right() - margin - w))
        y = max(geo.top() + margin, min(y, geo.bottom() - margin - h))
        self.move(x, y)
        self.show()
        self.raise_()
        self._hide_timer.start(ms)


# ================= AI 对话相关窗口 =================

CHAT_QSS = """
QDialog { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
           stop:0 #FDF2F7, stop:1 #FBE4EF);
           font-family: 'Microsoft YaHei'; }
QPushButton#linkBtn { color: #D66A94; border: none; background: transparent;
           font-size: 13px; }
QPushButton#linkBtn:hover { color: #B24D78; }
QPushButton#sendBtn { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
           stop:0 #FF87B2, stop:1 #F2609A); color: white; border: none;
           border-radius: 21px; font-size: 15px; }
QPushButton#sendBtn:disabled { background: #E9C4D6; }
QLineEdit#inputPill { background: #F9EEF4; border: none; border-radius: 18px;
           padding: 6px 14px; color: #4a3b52; font-size: 14px; }
QScrollArea { border: none; background: transparent; }
"""


class ChatWindow(QDialog):
    """聊天页 —— 粉彩风格：头像气泡、打字动画、圆角输入栏；回答同步到桌宠气泡与语音"""

    def __init__(self, pet):
        super().__init__(None)
        self.pet = pet
        self.engine = pet.chat_engine
        self._typing = False
        self._dots = 0
        self._pending = None
        self.setWindowTitle("和小雪聊天")
        self.resize(440, 580)
        self.setStyleSheet(CHAT_QSS)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------- 顶栏 ----------
        bar = QHBoxLayout()
        bar.setContentsMargins(14, 12, 14, 12)
        avatar = QLabel("雪")
        avatar.setFixedSize(40, 40)
        avatar.setAlignment(Qt.AlignCenter)
        avatar.setStyleSheet("background: qlineargradient(x1:0,y1:0,x2:1,y2:1,"
                             " stop:0 #FF9EC4, stop:1 #F2679E); color: white;"
                             " border-radius: 20px; font-size:16px; font-weight:bold;")
        bar.addWidget(avatar)
        title_col = QVBoxLayout()
        title = QLabel("小雪")
        title.setStyleSheet("color:#4a3b52; font-size:17px; font-weight:bold;")
        self.status = QLabel()
        self.status.setStyleSheet("color:#B284A0; font-size:12px;")
        title_col.addWidget(title)
        title_col.addWidget(self.status)
        bar.addLayout(title_col, 1)
        clear_btn = QPushButton("清空")
        clear_btn.setObjectName("linkBtn")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.clicked.connect(self._clear_history)
        bar.addWidget(clear_btn)
        root.addLayout(bar)

        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet("background:#F3DCE7; border:none;")
        root.addWidget(line)

        # ---------- 消息区 ----------
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        msg_holder = QWidget()
        self.msg_box = QVBoxLayout(msg_holder)
        self.msg_box.setContentsMargins(14, 12, 14, 12)
        self.msg_box.setSpacing(6)
        self.msg_box.addStretch(1)
        self.scroll.setWidget(msg_holder)
        root.addWidget(self.scroll, 1)

        # ---------- 输入栏 ----------
        bottom = QHBoxLayout()
        bottom.setContentsMargins(12, 10, 12, 12)
        self.input = QLineEdit()
        self.input.setObjectName("inputPill")
        self.input.setPlaceholderText("和她说点什么…")
        self.input.returnPressed.connect(self.do_send)
        bottom.addWidget(self.input, 1)
        self.send_btn = QPushButton("➤")
        self.send_btn.setObjectName("sendBtn")
        self.send_btn.setFixedSize(42, 42)
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.clicked.connect(self.do_send)
        bottom.addWidget(self.send_btn)
        root.addLayout(bottom)

        self._typing_timer = QTimer(self)
        self._typing_timer.setInterval(450)
        self._typing_timer.timeout.connect(self._tick_typing)

        for role, content in self.engine.history:
            self._add_bubble(role, content)
        if not self.engine.history:
            self._add_bubble("assistant", "哼，终于肯来找我聊天啦？想说什么就说吧。")
        self.refresh_status()

    # ---------- 气泡 ----------

    def _make_bubble_row(self, role: str, text: str):
        """返回 (行布局, 气泡 QLabel)"""
        is_user = role == "user"
        tv = QLabel(text)
        tv.setWordWrap(True)
        tv.setMaximumWidth(300)
        tv.setTextInteractionFlags(Qt.TextSelectableByMouse)
        if is_user:
            tv.setStyleSheet("background:#F87EA6; color:white; border-radius:14px;"
                             "border-top-right-radius:4px; padding:9px 13px; font-size:14px;")
        elif role == "error":
            tv.setStyleSheet("background:#FDECEA; color:#C03953; border:1px solid #F5B7B1;"
                             "border-radius:14px; padding:9px 13px; font-size:14px;")
        else:
            tv.setStyleSheet("background:white; color:#4a3b52; border-radius:14px;"
                             "border-top-left-radius:4px; padding:9px 13px; font-size:14px;")
        row = QHBoxLayout()
        if is_user:
            row.addStretch(1)
            row.addWidget(tv)
        else:
            av = QLabel("雪")
            av.setFixedSize(30, 30)
            av.setAlignment(Qt.AlignCenter)
            av.setStyleSheet("background: qlineargradient(x1:0,y1:0,x2:1,y2:1,"
                             " stop:0 #FF9EC4, stop:1 #F2679E); color: white;"
                             " border-radius: 15px; font-size:12px; font-weight:bold;")
            row.addWidget(av)
            row.addWidget(tv, 1)
            row.addStretch(0)
        return row, tv

    def _add_bubble(self, role: str, text: str):
        row, _tv = self._make_bubble_row(role, text)
        self.msg_box.insertLayout(self.msg_box.count() - 1, row)
        self._scroll_bottom()

    def _clear_rows(self):
        while self.msg_box.count() > 1:
            item = self.msg_box.takeAt(0)
            lay = item.layout()
            if lay:
                while lay.count():
                    it = lay.takeAt(0)
                    if it.widget():
                        it.widget().deleteLater()

    def _scroll_bottom(self):
        def _do():
            sb = self.scroll.verticalScrollBar()
            sb.setValue(sb.maximum())
        QTimer.singleShot(30, _do)

    def refresh_status(self):
        a = self.engine.affinity
        self.status.setText(f"好感 {a.tier_name()}｜心情：{a.mood_label()}")

    # ---------- 打字动画 ----------

    def _tick_typing(self):
        if not self._typing or self._pending is None:
            self._typing_timer.stop()
            return
        self._dots += 1
        self._pending.setText("…" * (1 + self._dots % 3))

    # ---------- 发送 ----------

    def do_send(self):
        text = self.input.text().strip()
        if not text:
            return
        self.input.clear()
        self._add_bubble("user", text)
        self.send_btn.setEnabled(False)
        row, tv = self._make_bubble_row("assistant", "…")
        self._pending = tv
        self.msg_box.insertLayout(self.msg_box.count() - 1, row)
        self._scroll_bottom()
        self._typing = True
        self._dots = 0
        self._typing_timer.start()
        job = self.engine.ask(text)
        job.done.connect(self._on_reply)

    def _on_reply(self, reply, err):
        self._typing = False
        self._typing_timer.stop()
        self.send_btn.setEnabled(True)
        self.refresh_status()
        if self._pending is not None:
            if reply:
                self._pending.setText(reply)
                # 联动桌宠：气泡 + 语音 + 开心
                self.pet._set_state("happy", 2.0)
                self.pet.say(reply, 6000)
            else:
                self._pending.setText(f"（出错了）{err}")
                self._pending.setStyleSheet(
                    "background:#FDECEA; color:#C03953; border:1px solid #F5B7B1;"
                    "border-radius:14px; padding:9px 13px; font-size:14px;")
            self._pending = None
        self._scroll_bottom()

    def _clear_history(self):
        self.engine.clear_history()
        self._clear_rows()
        self._add_bubble("assistant", "哼……记录没了。这次的聊天，我可要认真记着。")
        self.status.setText("对话已清空（长期记忆不受影响）")
        QTimer.singleShot(4000, self.refresh_status)


class QuickAskDialog(QDialog):
    """快捷提问：小卡片，提问后关闭，答案由桌宠气泡说出（过渡语不进语音）"""

    def __init__(self, pet):
        super().__init__(None)
        self.pet = pet
        self.setWindowTitle("快捷提问")
        self.setStyleSheet(CHAT_QSS)
        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setObjectName("inputPill")
        self.input.setPlaceholderText("想问她什么…")
        self.input.returnPressed.connect(self.do_ask)
        row.addWidget(self.input, 1)
        btn = QPushButton("问")
        btn.setObjectName("sendBtn")
        btn.setFixedSize(36, 36)
        btn.setCursor(Qt.PointingHandCursor)
        btn.clicked.connect(self.do_ask)
        row.addWidget(btn)
        lay.addLayout(row)
        self.resize(380, 90)

    def do_ask(self):
        text = self.input.text().strip()
        if not text:
            return
        self.close()
        self.pet.say("嗯……让我想想。", 2500, voice=False)
        job = self.pet.chat_engine.ask(text)
        job.done.connect(self.pet._on_quick_reply)


class MemoryWindow(QDialog):
    """长期记忆管理：增删 / 清空（删记忆她会难过并扣好感）"""

    def __init__(self, pet):
        super().__init__(None)
        self.pet = pet
        self.memory = pet.chat_engine.memory
        self.setWindowTitle("记忆管理")
        self.setStyleSheet(CHAT_QSS)
        self.resize(430, 520)
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)

        head = QHBoxLayout()
        title = QLabel("她记住的事情")
        title.setStyleSheet("color:#4a3b52; font-size:16px; font-weight:bold;")
        head.addWidget(title)
        head.addStretch(1)
        clear_btn = QPushButton("清空全部")
        clear_btn.setObjectName("linkBtn")
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.clicked.connect(self._clear_all)
        head.addWidget(clear_btn)
        root.addLayout(head)

        self.listw = QListWidget()
        self.listw.setStyleSheet(
            "QListWidget { background: white; border: none; border-radius: 12px; }"
            "QListWidget::item { border-bottom: 1px solid #F6E3ED; }")
        root.addWidget(self.listw, 1)

        bottom = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setObjectName("inputPill")
        self.input.setPlaceholderText("写下要让她记住的事…")
        self.input.returnPressed.connect(self._add)
        bottom.addWidget(self.input, 1)
        add_btn = QPushButton("记住")
        add_btn.setObjectName("sendBtn")
        add_btn.setFixedSize(52, 36)
        add_btn.setCursor(Qt.PointingHandCursor)
        add_btn.clicked.connect(self._add)
        bottom.addWidget(add_btn)
        root.addLayout(bottom)
        self._reload()

    def _reload(self):
        self.listw.clear()
        for it in self.memory.list():
            item = QListWidgetItem(self.listw)
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(10, 6, 10, 6)
            lab = QLabel(it.text)
            lab.setWordWrap(True)
            lab.setStyleSheet("color:#4a3b52; font-size:13px;")
            lay.addWidget(lab, 1)
            del_btn = QPushButton("删")
            del_btn.setFixedSize(28, 28)
            del_btn.setStyleSheet("border:none; color:#D66A94; font-size:13px;")
            del_btn.setCursor(Qt.PointingHandCursor)
            del_btn.clicked.connect(lambda _=False, iid=it.id: self._delete(iid))
            lay.addWidget(del_btn)
            item.setSizeHint(row.sizeHint())
            self.listw.setItemWidget(item, row)

    def _add(self):
        text = self.input.text().strip()
        if not text:
            return
        self.memory.add(text)
        self.input.clear()
        self._reload()

    def _delete(self, item_id):
        if self.memory.delete(item_id):
            self.pet.affinity.subtract(2)      # 删掉她的记忆她会难过
            self.pet.affinity.bump_mood(-2)
            self._reload()

    def _clear_all(self):
        if QMessageBox.question(self, "清空记忆",
                                "要抹掉她记住的所有事情吗？她会很伤心的。",
                                QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) != QMessageBox.Yes:
            return
        n = self.memory.count()
        self.memory.clear()
        if n:
            self.pet.affinity.subtract(15)
            self.pet.affinity.bump_mood(-15)
            self.pet._set_state("cry", 3.6)
            self.pet.say(random.choice(LINES["hurt"]), 4500)
        self._reload()


class SchemeChip(QPushButton):
    """AI 方案 chip：点一下应用，右键删除"""

    def __init__(self, dialog, name: str):
        super().__init__(name)
        self.dialog = dialog
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(
            "QPushButton { background:#F9EEF4; color:#4a3b52; border:1px solid #E7C6D8;"
            " border-radius: 14px; padding: 4px 12px; font-size: 12px; }"
            "QPushButton:checked { background:#F87EA6; color:white; border-color:#F2609A; }")

    def mousePressEvent(self, ev):
        if ev.button() == Qt.RightButton:
            self.dialog.delete_scheme(self.text())
            return
        super().mousePressEvent(ev)


class SettingsDialog(QDialog):
    """设置：AI 方案 chips / 尺寸滑杆 / 气泡位置 / 重置好感度"""

    POS_KEYS = ["top", "bottom", "left", "right"]

    def __init__(self, pet):
        super().__init__(None)
        self.pet = pet
        self.llm = pet.cfg["llm"]
        self._test_job = None
        self.setWindowTitle("桌宠设置")
        self.setStyleSheet(CHAT_QSS)
        self.resize(470, 640)
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)

        field_qss = ("QLineEdit, QSpinBox, QComboBox { background:white;"
                     " border:1px solid #E7C6D8; border-radius:8px; padding:4px 8px;"
                     " color:#4a3b52; }")
        group_qss = ("QGroupBox { color:#4a3b52; font-weight:bold; border:1px solid #EFD3E1;"
                     " border-radius:10px; margin-top:10px; background:rgba(255,255,255,120); }"
                     "QGroupBox::title { subcontrol-origin: margin; left:10px; }"
                     + field_qss)

        # ---------- AI 对话 ----------
        g_ai = QGroupBox("AI 对话")
        g_ai.setStyleSheet(group_qss)
        ai_lay = QVBoxLayout(g_ai)
        self.chk_enabled = QCheckBox("开启 AI 对话（OpenAI 兼容接口）")
        self.chk_enabled.setChecked(bool(self.llm.get("enabled")))
        ai_lay.addWidget(self.chk_enabled)

        grid = QVBoxLayout()
        self.ed_base = QLineEdit(self.llm.get("base_url", ""))
        self.ed_base.setPlaceholderText("https://api.deepseek.com/v1")
        self.ed_key = QLineEdit(self.llm.get("api_key", ""))
        self.ed_key.setEchoMode(QLineEdit.Password)
        self.ed_key.setPlaceholderText("sk-…")
        self.ed_model = QLineEdit(self.llm.get("model", ""))
        self.ed_model.setPlaceholderText("deepseek-chat")
        for label, w in (("接口地址", self.ed_base), ("API Key", self.ed_key),
                         ("模型", self.ed_model)):
            r = QHBoxLayout()
            cap = QLabel(label)
            cap.setFixedWidth(60)
            cap.setStyleSheet("color:#8a6f80; font-size:13px; border:none;")
            r.addWidget(cap)
            r.addWidget(w, 1)
            grid.addLayout(r)
        ai_lay.addLayout(grid)

        # 方案 chips：点击应用 · 右键删除
        hint = QLabel("方案：点击应用 · 右键删除")
        hint.setStyleSheet("color:#B284A0; font-size:12px; border:none;")
        ai_lay.addWidget(hint)
        self.chips_box = QHBoxLayout()
        self._reload_chips()
        ai_lay.addLayout(self.chips_box)
        ops = QHBoxLayout()
        save_btn = QPushButton("把当前配置存为方案")
        save_btn.setObjectName("linkBtn")
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.clicked.connect(self._save_scheme)
        ops.addWidget(save_btn)
        ops.addStretch(1)
        test_btn = QPushButton("测试连接")
        test_btn.setObjectName("linkBtn")
        test_btn.setCursor(Qt.PointingHandCursor)
        test_btn.clicked.connect(self._test_conn)
        ops.addWidget(test_btn)
        ai_lay.addLayout(ops)
        self.test_result = QLabel("")
        self.test_result.setStyleSheet("color:#8a6f80; font-size:12px; border:none;")
        ai_lay.addWidget(self.test_result)
        root.addWidget(g_ai)

        # ---------- 记忆 ----------
        g_mem = QGroupBox("长期记忆")
        g_mem.setStyleSheet(group_qss)
        mem_lay = QVBoxLayout(g_mem)
        self.chk_memory = QCheckBox("开启长期记忆（自动整理 / 按话题召回）")
        self.chk_memory.setChecked(bool(self.llm.get("memory_enabled", True)))
        mem_lay.addWidget(self.chk_memory)
        r1 = QHBoxLayout()
        r1.addWidget(QLabel("每次召回条数"))
        self.spin_recall = QSpinBox()
        self.spin_recall.setRange(1, 10)
        self.spin_recall.setValue(int(self.llm.get("recall_k", 3)))
        r1.addWidget(self.spin_recall)
        r1.addStretch(1)
        r1.addWidget(QLabel("每 N 轮整理一次记忆"))
        self.spin_summary = QSpinBox()
        self.spin_summary.setRange(2, 50)
        self.spin_summary.setValue(int(self.llm.get("summary_every", 8)))
        r1.addWidget(self.spin_summary)
        mem_lay.addLayout(r1)
        self.chk_emb = QCheckBox("语义召回 Embedding（可选，接口需支持 /embeddings）")
        self.chk_emb.setChecked(bool(self.llm.get("emb_enabled")))
        mem_lay.addWidget(self.chk_emb)
        emb_grid = QVBoxLayout()
        self.ed_emb_base = QLineEdit(self.llm.get("emb_base_url", ""))
        self.ed_emb_key = QLineEdit(self.llm.get("emb_api_key", ""))
        self.ed_emb_key.setEchoMode(QLineEdit.Password)
        self.ed_emb_model = QLineEdit(self.llm.get("emb_model", ""))
        for label, w in (("接口地址", self.ed_emb_base), ("API Key", self.ed_emb_key),
                         ("模型", self.ed_emb_model)):
            r = QHBoxLayout()
            cap = QLabel(label)
            cap.setFixedWidth(60)
            cap.setStyleSheet("color:#8a6f80; font-size:13px; border:none;")
            r.addWidget(cap)
            r.addWidget(w, 1)
            emb_grid.addLayout(r)
        mem_lay.addLayout(emb_grid)
        mem_ops = QHBoxLayout()
        open_mem_btn = QPushButton("打开记忆管理…")
        open_mem_btn.setObjectName("linkBtn")
        open_mem_btn.setCursor(Qt.PointingHandCursor)
        open_mem_btn.clicked.connect(lambda: (self.accept(), self.pet._open_memory()))
        mem_ops.addWidget(open_mem_btn)
        mem_ops.addStretch(1)
        mem_lay.addLayout(mem_ops)
        root.addWidget(g_mem)
        self.chk_emb.toggled.connect(self._toggle_emb)
        self._toggle_emb(self.chk_emb.isChecked())

        # ---------- 显示 ----------
        g_show = QGroupBox("显示")
        g_show.setStyleSheet(group_qss)
        show_lay = QVBoxLayout(g_show)
        r_pos = QHBoxLayout()
        cap = QLabel("气泡位置")
        cap.setFixedWidth(60)
        cap.setStyleSheet("color:#8a6f80; font-size:13px; border:none;")
        r_pos.addWidget(cap)
        self.combo_pos = QComboBox()
        for k in self.POS_KEYS:
            self.combo_pos.addItem(BUBBLE_POS_LABELS[k], k)
        idx = self.POS_KEYS.index(self.pet.cfg.get("bubble_pos", "top"))
        self.combo_pos.setCurrentIndex(max(0, idx))
        r_pos.addWidget(self.combo_pos, 1)
        show_lay.addLayout(r_pos)
        r_size = QHBoxLayout()
        cap = QLabel("大小")
        cap.setFixedWidth(60)
        cap.setStyleSheet("color:#8a6f80; font-size:13px; border:none;")
        r_size.addWidget(cap)
        self.size_slider = QSlider(Qt.Horizontal)
        self.size_slider.setRange(5, 200)          # 滑杆拖到 200%，更多用数字框输入
        init_pct = int(self.pet.cfg.get("size_pct") or 45)
        self.size_slider.setValue(min(init_pct, 200))
        self.size_spin = QSpinBox()
        self.size_spin.setRange(5, 9999)           # 百分比无上限
        self.size_spin.setSuffix("%")
        self.size_spin.setValue(init_pct)
        self.size_spin.setMinimumWidth(80)
        self.size_slider.valueChanged.connect(self.size_spin.setValue)
        self.size_spin.valueChanged.connect(
            lambda v: self.size_slider.setValue(min(v, self.size_slider.maximum())))
        r_size.addWidget(self.size_slider, 1)
        r_size.addWidget(self.size_spin)
        show_lay.addLayout(r_size)
        root.addWidget(g_show)

        # ---------- 好感度 ----------
        g_aff = QGroupBox("好感度")
        g_aff.setStyleSheet(group_qss)
        aff_lay = QVBoxLayout(g_aff)
        self.aff_label = QLabel(self.pet.affinity.summary())
        self.aff_label.setStyleSheet("color:#4a3b52; font-size:13px; border:none;")
        aff_lay.addWidget(self.aff_label)
        reset_btn = QPushButton("重置好感度…")
        reset_btn.setObjectName("linkBtn")
        reset_btn.setCursor(Qt.PointingHandCursor)
        reset_btn.clicked.connect(self._reset_affinity)
        aff_lay.addWidget(reset_btn)
        root.addWidget(g_aff)

        # ---------- 确定 / 取消 ----------
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        btns.setStyleSheet("QPushButton { background:#F87EA6; color:white; border:none;"
                           " border-radius: 14px; padding: 6px 18px; }")
        root.addWidget(btns)

    # ---------- 方案 chips ----------

    def _reload_chips(self):
        while self.chips_box.count():
            item = self.chips_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for sc in self.llm.get("schemes", []):
            chip = SchemeChip(self, sc.get("name", "?"))
            chip.clicked.connect(lambda _=False, s=sc, c=chip: self._on_chip(s, c))
            self.chips_box.addWidget(chip)
        self.chips_box.addStretch(1)

    def _on_chip(self, sc, chip):
        for i in range(self.chips_box.count()):
            w = self.chips_box.itemAt(i).widget()
            if isinstance(w, SchemeChip) and w is not chip:
                w.setChecked(False)
        self.ed_base.setText(sc.get("baseUrl", ""))
        self.ed_key.setText(sc.get("apiKey", ""))
        self.ed_model.setText(sc.get("model", ""))

    def delete_scheme(self, name: str):
        if QMessageBox.question(self, "删除方案", f"删除方案「{name}」？",
                                QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) != QMessageBox.Yes:
            return
        self.llm["schemes"] = [s for s in self.llm.get("schemes", [])
                               if s.get("name") != name]
        self._reload_chips()

    def _save_scheme(self):
        name, ok = QInputDialog.getText(self, "存为方案", "方案名字：",
                                        text=self.ed_model.text().strip() or "方案")
        if not ok or not name.strip():
            return
        name = name.strip()
        self.llm["schemes"] = [s for s in self.llm.get("schemes", [])
                               if s.get("name") != name]
        self.llm["schemes"].append({
            "name": name,
            "baseUrl": self.ed_base.text().strip(),
            "apiKey": self.ed_key.text().strip(),
            "model": self.ed_model.text().strip(),
        })
        self._reload_chips()

    # ---------- 测试连接 ----------

    def _test_conn(self):
        cfg = {"base_url": self.ed_base.text().strip(),
               "api_key": self.ed_key.text().strip(),
               "model": self.ed_model.text().strip()}
        self.test_result.setText("测试中…")
        self._test_job = _TestJob()

        def worker():
            msg = LlmClient(cfg).test_connection()
            self._test_job.done.emit(msg)

        self._test_job.done.connect(self._on_test_done)
        threading.Thread(target=worker, daemon=True).start()

    def _on_test_done(self, msg):
        self.test_result.setText("连接成功，她会说“哼，算你靠谱”。" if msg is None
                                 else f"连接失败：{msg}")

    def _toggle_emb(self, on: bool):
        for w in (self.ed_emb_base, self.ed_emb_key, self.ed_emb_model):
            w.setEnabled(on)

    # ---------- 好感度 ----------

    def _reset_affinity(self):
        if QMessageBox.question(self, "重置好感度",
                                "确定要重置好感度吗？所有进度将清零，无法恢复。",
                                QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) != QMessageBox.Yes:
            return
        self.pet.affinity.reset()
        self.aff_label.setText(self.pet.affinity.summary())
        self.pet._refresh_tray_menu()
        QMessageBox.information(self, "完成", "好感度已重置。她假装没事，其实有点失落……")

    # ---------- 保存 ----------

    def accept(self):
        llm = self.llm
        llm["enabled"] = self.chk_enabled.isChecked()
        llm["base_url"] = self.ed_base.text().strip()
        llm["api_key"] = self.ed_key.text().strip()
        llm["model"] = self.ed_model.text().strip()
        llm["memory_enabled"] = self.chk_memory.isChecked()
        llm["recall_k"] = self.spin_recall.value()
        llm["summary_every"] = self.spin_summary.value()
        llm["emb_enabled"] = self.chk_emb.isChecked()
        llm["emb_base_url"] = self.ed_emb_base.text().strip()
        llm["emb_api_key"] = self.ed_emb_key.text().strip()
        llm["emb_model"] = self.ed_emb_model.text().strip()
        pet = self.pet
        pet.cfg["bubble_pos"] = self.combo_pos.currentData() or "top"
        pet.cfg["size_pct"] = self.size_spin.value()
        pet.cfg["size"] = ""          # 滑杆自定义后清除预设标记
        pet.scale = pet._calc_scale()
        pet._flat_cache.clear()
        pet.rig.clear_cache()
        pet._apply_size()
        pet._clamp_pos()
        save_config(pet.cfg)
        pet._refresh_tray_menu()
        super().accept()


class _TestJob(QObject):
    """测试连接的跨线程回调载体"""
    done = pyqtSignal(object)


class PetWidget(QWidget):
    STATES = ("idle", "walk", "sleep", "happy", "shy", "wave",
              "angry", "cry", "eat", "heart", "lie", "read", "giggle", "confused")

    def __init__(self):
        super().__init__(None)
        self.cfg = load_config()
        self.bubble = Bubble()
        self.tray = None

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)

        os.makedirs(DATA_DIR, exist_ok=True)
        self.affinity = Affinity(os.path.join(DATA_DIR, "affinity.json"))
        self.pomodoro = Pomodoro()
        self.todos = TodoStore(os.path.join(DATA_DIR, "todos.json"))
        self.memory = MemoryStore(os.path.join(DATA_DIR, "memory.json"))
        self.chat_engine = ChatEngine(self.cfg["llm"], self.affinity, self.memory)
        self._last_tier = self.affinity.tier()
        self._last_band = self.affinity.mood_band()
        self.body_tap_count = 0
        self.last_body_tap = 0.0
        self._chat_win = None
        self._quick_win = None
        self._mem_win = None
        self._set_win = None

        self.tts = TTSEngine(self.cfg["tts"], os.path.join(APP_DIR, "cache", "tts"), self)
        self.tts.speech_failed.connect(lambda e: print("[tts]", e))

        self.rig = Rig(RIG_DIR)

        self._flat_cache = {}
        self._src = {}

        self.outfit = self.cfg.get("outfit", "uniform")
        if self.outfit not in OUTFITS:
            self.outfit = "uniform"

        self.state = "idle"
        self.rig_mode = self.rig.available(self.outfit)
        self.rig_action = None
        self.scale = self._calc_scale()
        self.phase = 0
        self.facing = 1
        self.walk_dir = 1
        self.walk_frame = 0
        self.react_until = 0.0
        self.pat_count = 0
        self.last_pat_time = 0.0
        self.last_interact = time.time()
        self.last_period = None
        self.drag_anchor = None
        self.drag_moved = False
        self._was_hidden = False

        self.next_blink = time.time() + random.uniform(2.5, 4.5)
        self.blink_until = 0.0

        self.particles = []
        self.last_particle = 0.0

        self.pat_timer = QTimer(self)
        self.pat_timer.setSingleShot(True)
        self.pat_timer.setInterval(260)
        self.pat_timer.timeout.connect(self._do_pat)

        if not self.rig.available(self.outfit) and not self._flat("idle").isNull():
            pass
        self._apply_size()

        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self._tick)
        self.anim_timer.start(55)

        self.brain_timer = QTimer(self)
        self.brain_timer.timeout.connect(self._brain)
        self.brain_timer.start(5000)

        self.greet_timer = QTimer(self)
        self.greet_timer.timeout.connect(self._check_greeting)
        self.greet_timer.start(60000)

        self.tool_timer = QTimer(self)
        self.tool_timer.timeout.connect(self._tick_tools)
        self.tool_timer.start(1000)

        self._last_hour = datetime.now().hour
        self._last_remind = 0.0

    # ---------- 素材 ----------

    def _flat(self, name: str) -> QPixmap:
        """按当前穿搭取图；非水手服缺图时返回空图，绝不回退到水手服"""
        key = (self.outfit, name)
        if key in self._src:
            return self._src[key]
        if self.outfit == "uniform":
            path = os.path.join(ASSET_DIR, f"{name}.png")
        else:
            path = os.path.join(ASSET_DIR, "outfits", self.outfit, f"{name}.png")
        pm = QPixmap(path) if os.path.exists(path) else QPixmap()
        self._src[key] = pm
        return pm

    def _has_art(self, name: str) -> bool:
        return not self._flat(name).isNull()

    def _flat_scaled(self, name: str) -> QPixmap:
        key = (name, self.facing, self.scale, self.outfit)
        if key in self._flat_cache:
            return self._flat_cache[key]
        pm = self._flat(name)
        if pm.isNull():
            return pm
        if self.facing < 0:
            pm = pm.transformed(QTransform().scale(-1, 1), Qt.SmoothTransformation)
        h = int(pm.height() * self.scale)
        w = max(1, int(pm.width() * h / pm.height()))
        pm = pm.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self._flat_cache[key] = pm
        return pm

    def _state_flat_name(self) -> str:
        if self.state == "sleep":
            return "sleepy"
        if self.state == "walk":
            return "walk" if self.walk_frame == 0 else "walk2"
        return self.state

    def _apply_size(self):
        """按当前状态的实际素材测窗口：flat 动作图（如趴着的横图）宽高比与站立骨架不同"""
        if self.rig_mode and self.rig.available(self.outfit):
            w, h = self.rig.measure(self.outfit, self.scale)
        else:
            pm = self._flat_scaled(self._state_flat_name())
            if pm.isNull():
                pm = self._flat_scaled("idle")
            if not pm.isNull():
                w, h = pm.width(), pm.height()
            elif self.rig.available(self.outfit):
                w, h = self.rig.measure(self.outfit, self.scale)
            else:
                return
        self.win_w = max(1, w) + 28
        self.win_h = max(1, h) + 28
        # 保持底边不动，状态切换时宠物脚下位置不跳
        bottom = self.y() + self.height()
        self.resize(self.win_w, self.win_h)
        self.move(self.x(), bottom - self.height())
        self.update()

    # ---------- 绘制 ----------

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        if self.rig_mode and self.rig.available(self.outfit):
            p = self._idle_params()
            self.rig.draw(painter, self.outfit, self.facing, self.scale, 14, 14, p)
        else:
            pm = self._flat_scaled(self._state_flat_name())
            if pm.isNull():
                pm = self._flat_scaled("idle")
            if not pm.isNull():
                base_w, base_h = self.width() - 28, self.height() - 28
                dy = int(math.sin(self.phase * 0.18) * 2) if self.state in (
                    "sleep", "read", "lie") else 0
                x = 14 + (base_w - pm.width()) // 2
                y = 14 + (base_h - pm.height()) + dy
                painter.drawPixmap(x, y, pm)

        self._paint_particles(painter)
        painter.end()

    def _eff_state(self) -> str:
        """当前实际表现的动作名（骨架动作优先）"""
        if self.rig_action:
            return self.rig_action["kind"]
        return self.state

    def _action_motion(self, kind: str, t: float):
        """骨架驱动的动作：返回 (dx, dy, tilt, hold_blink)
        数值以 600px 画布为基准，实际像素 = 值 * 显示高度/600（约 0.45 倍）"""
        s = math.sin
        if kind == "happy":
            return 0.0, -abs(s(t * 2.6)) * 24, 4.0 * s(t * 2.6), False
        if kind == "heart":
            return 0.0, -abs(s(t * 1.8)) * 16, 3.0 * s(t * 1.8), False
        if kind == "shy":
            return s(t * 5.0) * 9, 0.0, -5.0, False
        if kind == "angry":
            return 0.0, -abs(s(t * 4.6)) * 14, 6.0 * s(t * 4.6), False
        if kind == "cry":
            return s(t * 6.5) * 4, abs(s(t * 3.0)) * 2.5, -2.5, False
        if kind == "eat":
            return 0.0, s(t * 1.9) * 6, 3.0 * s(t * 1.3), False
        if kind == "giggle":
            return s(t * 4.2) * 6, 0.0, -4.0, False
        if kind == "confused":
            return 0.0, 0.0, 9.0 * s(t * 0.6), False
        if kind == "wave":
            return 5.0 * s(t * 1.2), 0.0, 8.0 * s(t * 1.2) + 3.0, False
        if kind == "walk":
            return 6.0 * s(t * 3.0), -abs(s(t * 3.0)) * 5.0, 0.0, False
        if kind in ("read", "lie"):
            return 0.0, s(t * 0.5) * 3.5, 3.0 * s(t * 0.4), False
        if kind == "sleep":
            return 0.0, s(t * 0.4) * 2.5, 0.0, False
        return 0.0, 0.0, 0.0, False

    def _idle_params(self) -> dict:
        t = self.phase * 0.055
        speaking = self.tts.speaking
        eff = self._eff_state()
        adx, ady, atilt, hold_blink = self._action_motion(eff, t)
        p = {
            "breath": math.sin(t),
            "tilt": 3.2 * math.sin(t * 0.55) + atilt +
                    (1.6 * math.sin(t * 2.7) if speaking else 0.0),
            "dx": 2.2 * math.sin(t * 0.75) + adx,
            "dy": 1.4 * math.sin(t * 1.15) + ady,
            "mouth": self.tts.current_level() if speaking else 0.0,
            "blink": hold_blink or bool(self.blink_until and time.time() < self.blink_until),
        }
        return p

    def _paint_particles(self, painter):
        for pt in self.particles:
            alpha = max(0, min(255, int(255 * pt["life"])))
            if pt["kind"] == "heart":
                s, x, y = pt["size"], pt["x"], pt["y"]
                path = QPainterPath()
                path.moveTo(x, y + s * 0.9)
                path.cubicTo(x - s * 1.1, y + s * 0.1, x - s * 0.7, y - s * 0.7, x, y - s * 0.1)
                path.cubicTo(x + s * 0.7, y - s * 0.7, x + s * 1.1, y + s * 0.1, x, y + s * 0.9)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(255, 110, 155, alpha))
                painter.drawPath(path)
            elif pt["kind"] == "z":
                painter.setPen(QColor(130, 140, 210, alpha))
                painter.setFont(QFont("Arial", int(pt["size"]), QFont.Bold))
                painter.drawText(int(pt["x"]), int(pt["y"]), "Z")
            else:  # note 音符（说话时）
                painter.setPen(QColor(180, 120, 200, alpha))
                painter.setFont(QFont("Arial", int(pt["size"]), QFont.Bold))
                painter.drawText(int(pt["x"]), int(pt["y"]), "♪")

    def _spawn_particle(self, kind: str):
        cx = self.width() // 2
        if kind == "heart":
            self.particles.append({
                "kind": "heart", "x": cx + random.randint(-30, 30),
                "y": self.height() * 0.30, "vx": random.uniform(-0.5, 0.5),
                "vy": random.uniform(-1.6, -0.9), "life": 1.0,
                "size": random.uniform(5, 9)})
        elif kind == "z":
            self.particles.append({
                "kind": "z", "x": cx + random.randint(0, 24),
                "y": self.height() * 0.22, "vx": random.uniform(0.1, 0.5),
                "vy": random.uniform(-0.8, -0.5), "life": 1.0,
                "size": random.randint(12, 18)})
        else:
            self.particles.append({
                "kind": "note", "x": cx + random.randint(-20, 26),
                "y": self.height() * 0.26, "vx": random.uniform(0.2, 0.9),
                "vy": random.uniform(-1.0, -0.6), "life": 1.0,
                "size": random.randint(10, 15)})

    # ---------- 主循环 ----------

    def _tick(self):
        self.phase += 1
        now = time.time()

        if self.state == "walk":
            if self.phase % 3 == 0:
                self.walk_frame ^= 1
            speed = max(2, int(self.win_w * 0.02))
            self.move(self.x() + self.walk_dir * speed, self.y())
            geo = self.screen().availableGeometry()
            if self.x() <= geo.left() + 2 or self.x() + self.width() >= geo.right() - 2:
                self.walk_dir *= -1
                self.facing = self.walk_dir
        if self.state == "sleep" and now - self.last_particle > 1.1:
            self._spawn_particle("z")
            self.last_particle = now
        if self._eff_state() in ("happy", "heart") and now - self.last_particle > 0.28:
            self._spawn_particle("heart")
            self.last_particle = now
        if self.tts.speaking and now - self.last_particle > 0.7:
            self._spawn_particle("note")
            self.last_particle = now

        # 眨眼
        if self.state == "idle" and not self.rig_action:
            if self.blink_until and now > self.blink_until:
                self.blink_until = 0.0
                self.next_blink = now + random.uniform(2.5, 5.0)
            elif not self.blink_until and now > self.next_blink:
                self.blink_until = now + 0.12

        for pt in self.particles:
            pt["x"] += pt["vx"]
            pt["y"] += pt["vy"]
            pt["life"] -= 0.03
        self.particles = [p for p in self.particles if p["life"] > 0]

        if self.rig_action and now > self.rig_action["until"]:
            self._set_state("idle")
        if self.state not in ("idle", "walk", "sleep") and now > self.react_until:
            self._set_state("idle")
        if now - self.last_pat_time > 8:
            self.pat_count = 0

        self.update()

    def _set_state(self, new_state: str, duration: float = 0.0):
        """切换状态：有专属动作图就用图，没有就用骨架在新穿搭上做动作"""
        self.state = new_state
        self.walk_frame = 0
        self.blink_until = 0.0
        self.rig_action = None

        if new_state == "idle":
            self.rig_mode = self.rig.available(self.outfit)
        elif new_state == "walk":
            # 走路：有专属走路图用图，否则骨架原地迈步 + 窗口平移
            self.rig_mode = not self._has_art("walk")
            self.rig_mode = self.rig_mode and self.rig.available(self.outfit)
        elif self._state_flat_name() and self._has_art(self._state_flat_name()):
            self.rig_mode = False
        else:
            self.rig_mode = self.rig.available(self.outfit)
            if self.rig_mode:
                self.rig_action = {"kind": new_state,
                                   "until": time.time() + max(duration, 1.8)}

        if duration > 0:
            self.react_until = time.time() + duration
        self._apply_size()

    # ---------- 行为 ----------

    def _pick_idle_line(self) -> str:
        pool = TIER_LINES.get(self.affinity.tier()) or LINES["idle"]
        # 一半概率用档位专属，一半用通用
        return random.choice(pool if random.random() < 0.55 else LINES["idle"])

    def _brain(self):
        self.affinity.tick_companion()
        self.affinity.decay_mood()   # 心情随时间回落（内部按分钟节流）
        tier = self.affinity.tier()
        if tier != self._last_tier:
            self._last_tier = tier
            self.say(random.choice(LINES["affinity_up"]), 4500)

        # 心情跨档：变差会委屈/生气，变好会开心
        band = self.affinity.mood_band()
        if band != self._last_band:
            self._last_band = band
            if band <= -2:
                self._set_state("angry", 3.2)
                self.say(random.choice(LINES["mood_down"]), 4200)
            elif band == -1:
                self._set_state("cry", 3.0)
                self.say(random.choice(LINES["mood_down"]), 4200)
            elif band >= 2:
                self._set_state("heart", 3.0)
                self.say(random.choice(LINES["mood_up"]), 4200)
            elif band == 1:
                self._set_state("happy", 2.2)

        if self.state != "idle" or self.rig_action:
            return
        now = time.time()
        if now - self.last_interact > IDLE_SLEEP_AFTER:
            self._set_state("sleep")
            hour = datetime.now().hour
            if (hour >= 23 or hour < 5) and random.random() < 0.5:
                self.say(random.choice(LINES["goodnight"]), 5000)
            else:
                self.say(random.choice(LINES["sleepy"]), 5000)
            return

        names = list(ACTION_POOL.keys())
        weights = [ACTION_POOL[n][2] for n in names]
        pick = random.choices(names, weights=weights, k=1)[0]
        if pick == "none":
            return
        duration, line_key, _w = ACTION_POOL[pick]
        if pick == "murmur":
            self.say(self._pick_idle_line(), 4200)
            return
        if pick == "walk":
            self._start_walk()
            return
        self._set_state(pick, duration)
        if line_key and random.random() < 0.85:
            self.say(random.choice(LINES[line_key]), 4000)

    def _start_walk(self):
        self.walk_dir = random.choice([-1, 1])
        self.facing = self.walk_dir
        self._set_state("walk")
        if random.random() < 0.5:
            self.say(random.choice(LINES["walk"]), 3000)
        QTimer.singleShot(int(random.uniform(1200, 2800)), self._end_walk)

    def _end_walk(self):
        if self.state == "walk":
            self._set_state("idle")

    def _check_greeting(self):
        period = period_of(datetime.now().hour)
        if self.last_period is None:
            self.last_period = period
            self._set_state("wave", 2.8)
            self.say(random.choice(LINES["startup"]), 5000)
            return
        if period != self.last_period:
            self.last_period = period
            self.say(random.choice(LINES[period]), 5000)

    # ---------- 小工具 ----------

    def _tick_tools(self):
        # 整点报时
        hour = datetime.now().hour
        if hour != self._last_hour:
            self._last_hour = hour
            if self.cfg["tools"].get("hourly_chime", True):
                line = random.choice(LINES["chime"]).format(hour=hour)
                self.say(line, 5000)
        # 番茄钟
        if self.pomodoro.done():
            self.pomodoro.stop()
            self._set_state("happy", 2.5)
            self.say(random.choice(LINES["pomodoro_done"]), 6000)
        elif self.pomodoro.active:
            rem = self.pomodoro.remaining()
            # 每 5 分钟轻声提醒一次（仅气泡）
            if rem > 0 and rem % 300 < 2 and time.time() - self._last_remind > 10:
                self._last_remind = time.time()
                self._show_bubble(f"还剩 {fmt_clock(rem)}，加油～", 3000)

    def _start_pomodoro(self, minutes: int):
        self.pomodoro.start(minutes)
        self._set_state("happy", 2.0)
        self.say(random.choice(LINES["pomodoro_start"]).format(min=minutes), 4000)

    def _stop_pomodoro(self):
        was_active = self.pomodoro.active
        self.pomodoro.stop()
        if was_active:
            # 半途而废她会不高兴
            self.affinity.subtract(3)
            self.affinity.bump_mood(-8)
        self.say(random.choice(LINES["pomodoro_stop"]), 3000)

    def _show_todos(self):
        self._show_bubble(self.todos.full_text(), 6000)

    def _add_todo(self):
        text, ok = QInputDialog.getText(self, "添加待办", "要做什么呢？")
        if ok:
            if self.todos.add(text):
                self.say(random.choice(LINES["todo_ok"]), 3000)
            else:
                self.say(random.choice(LINES["todo_empty_input"]), 3000)

    def _toggle_todo(self):
        if not self.todos.items:
            self.say(random.choice(LINES["todo_none"]), 3000)
            return
        labels = [f"{i + 1}. {'✓' if it['done'] else '○'} {it['text']}"
                  for i, it in enumerate(self.todos.items)]
        item, ok = QInputDialog.getItem(self, "标记完成", "选择一项：", labels, 0, False)
        if ok and item:
            idx = labels.index(item)
            self.todos.toggle(idx)
            if self.todos.items[idx]["done"]:
                self._set_state("happy", 2.0)
                self.say("做完一项啦，真棒！", 3500)
            else:
                self.say("好，重新加回待办了。", 3000)

    # ---------- 互动 ----------

    def _calc_scale(self) -> float:
        """尺寸：滑杆百分比优先（5% 起，不设上限），否则回退小/中/大预设"""
        pct = self.cfg.get("size_pct")
        if pct:
            return max(0.05, float(pct) / 100)
        return SIZES.get(self.cfg.get("size", "中"), 0.45)

    def say(self, text: str, ms: int = 4000, voice: bool = True):
        """说话：气泡 + 语音；voice=False 时只冒泡不发声（如过渡语）"""
        if not text:
            return
        self._show_bubble(text, ms)
        if voice:
            self.tts.speak(text)

    def _show_bubble(self, text: str, ms: int = 4000):
        """按设置的气泡位置展示（贴边自动换边）"""
        self.bubble.say(text, self.x(), self.y(), self.width(), self.height(),
                        self.screen().availableGeometry(), ms,
                        self.cfg.get("bubble_pos", "top"))

    def _poke(self):
        self.last_interact = time.time()
        if self.state == "sleep":
            self._set_state("idle")
            self.affinity.bump_mood(-8)   # 睡得正香被吵醒，心情变差
            self.say(random.choice(LINES["wake"]), 3500)
            return True
        return False

    def _do_pat(self):
        if self.drag_moved:
            return
        self.pat_count += 1
        self.last_pat_time = time.time()
        self.last_interact = time.time()
        self.affinity.add(1, "pat")
        self.affinity.bump_mood(6)
        if self.state == "shy":
            self._set_state("angry", 3.0)
            self.say(random.choice(LINES["angry"]), 3500)
            return
        if self.pat_count >= 3:
            self.pat_count = 0
            self._set_state("shy", 2.6)
            self.say(random.choice(LINES["shy"]), 4000)
        else:
            self._set_state("happy", 2.0)
            self.say(random.choice(LINES["pat"]), 3500)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self.drag_anchor = ev.globalPos() - self.frameGeometry().topLeft()
            self.drag_moved = False
            self._poke()
            if ev.pos().y() < self.height() * HEAD_RATIO:
                self.pat_timer.start()
        elif ev.button() == Qt.RightButton:
            self._build_menu().exec_(ev.globalPos())

    def mouseMoveEvent(self, ev):
        if self.drag_anchor is not None and ev.buttons() & Qt.LeftButton:
            new_pos = ev.globalPos() - self.drag_anchor
            if (new_pos - self.pos()).manhattanLength() > 5:
                self.drag_moved = True
                self.pat_timer.stop()
            self.move(new_pos)

    def mouseReleaseEvent(self, ev):
        if ev.button() != Qt.LeftButton:
            return
        self.drag_anchor = None
        self._clamp_pos()
        self.cfg["x"], self.cfg["y"] = self.x(), self.y()
        save_config(self.cfg)
        if not self.drag_moved and ev.pos().y() >= self.height() * HEAD_RATIO:
            if not self._poke():
                now = time.time()
                if now - self.last_body_tap > 10:
                    self.body_tap_count = 0
                self.body_tap_count += 1
                self.last_body_tap = now
                if self.body_tap_count >= 5:
                    # 连戳 5 次：她会真的生气
                    self.body_tap_count = 0
                    self.affinity.subtract(2)
                    self.affinity.bump_mood(-6)
                    self._set_state("angry", 3.0)
                    self.say(random.choice(LINES["annoyed"]), 3800)
                else:
                    self.affinity.add(1, "click")
                    self.affinity.bump_mood(3)
                    self.say(random.choice(LINES["click"]), 3500)

    def mouseDoubleClickEvent(self, ev):
        self.pat_timer.stop()
        self.last_interact = time.time()
        self.affinity.add(2, "dblclick")
        self._set_state("happy", 2.4)
        self.say(random.choice(LINES["happy"]), 3500)

    # ---------- 菜单 ----------

    def _build_menu(self) -> QMenu:
        menu = QMenu(self)

        head = QAction(f"好感度：{self.affinity.summary()}", menu)
        head.setEnabled(False)
        menu.addAction(head)
        menu.addSeparator()

        act_chat = QAction("和她聊天…", menu)
        act_chat.triggered.connect(self._open_chat)
        menu.addAction(act_chat)
        act_ask = QAction("快捷提问…", menu)
        act_ask.triggered.connect(self._open_quick_ask)
        menu.addAction(act_ask)
        act_mem = QAction("记忆管理…", menu)
        act_mem.triggered.connect(self._open_memory)
        menu.addAction(act_mem)

        act_hide = QAction("躲起来（托盘可见）", menu)
        act_hide.triggered.connect(self._hide_pet)
        menu.addAction(act_hide)

        outfit_menu = menu.addMenu("换装")
        for key, label in OUTFITS.items():
            act = QAction(label, outfit_menu, checkable=True)
            act.setChecked(key == self.outfit)
            act.triggered.connect(lambda _=False, k=key: self._change_outfit(k))
            outfit_menu.addAction(act)

        size_menu = menu.addMenu("尺寸")
        for label in SIZES:
            act = QAction(label, size_menu, checkable=True)
            act.setChecked(label == self.cfg.get("size", "中"))
            act.triggered.connect(lambda _=False, lb=label: self._change_size(lb))
            size_menu.addAction(act)

        act_voice = QAction("让她说话（语音）", menu, checkable=True)
        act_voice.setChecked(self.tts.is_enabled())
        act_voice.setEnabled(self.tts.available)
        act_voice.triggered.connect(self._toggle_voice)
        menu.addAction(act_voice)

        menu.addSeparator()

        pomo = menu.addMenu("番茄钟")
        for mins in (25, 45, 15):
            a = QAction(f"{mins} 分钟", pomo)
            a.triggered.connect(lambda _=False, m=mins: self._start_pomodoro(m))
            pomo.addAction(a)
        if self.pomodoro.active:
            a_stop = QAction(f"停止（还剩 {fmt_clock(self.pomodoro.remaining())}）", pomo)
            a_stop.triggered.connect(self._stop_pomodoro)
            pomo.addAction(a_stop)

        todo_menu = menu.addMenu("待办清单")
        a_view = QAction("查看", todo_menu)
        a_view.triggered.connect(self._show_todos)
        todo_menu.addAction(a_view)
        a_add = QAction("添加一条…", todo_menu)
        a_add.triggered.connect(self._add_todo)
        todo_menu.addAction(a_add)
        a_toggle = QAction("标记完成…", todo_menu)
        a_toggle.triggered.connect(self._toggle_todo)
        todo_menu.addAction(a_toggle)

        act_chime = QAction("整点报时", menu, checkable=True)
        act_chime.setChecked(self.cfg["tools"].get("hourly_chime", True))
        act_chime.triggered.connect(self._toggle_chime)
        menu.addAction(act_chime)

        act_auto = QAction("开机自启", menu, checkable=True)
        act_auto.setChecked(autostart_enabled())
        act_auto.triggered.connect(self._toggle_autostart)
        menu.addAction(act_auto)

        act_set = QAction("设置…", menu)
        act_set.triggered.connect(self._open_settings)
        menu.addAction(act_set)

        menu.addSeparator()
        act_quit = QAction("退出", menu)
        act_quit.triggered.connect(self._quit)
        menu.addAction(act_quit)
        return menu

    def _refresh_tray_menu(self):
        if self.tray:
            self.tray.setContextMenu(self._build_menu())

    def _hide_pet(self):
        self._was_hidden = True
        self.hide()

    def _show_pet(self):
        self.show()
        if self._was_hidden:
            self._was_hidden = False
            self._set_state("cry", 3.2)
            self.say(random.choice(LINES["hidden_return"]), 4000)

    def _change_outfit(self, key: str):
        if key == self.outfit:
            return
        self.outfit = key
        self.cfg["outfit"] = key
        save_config(self.cfg)
        self._flat_cache.clear()
        self.rig.clear_cache()
        self._set_state("idle")
        self._apply_size()
        self.affinity.add(2, "outfit")
        self.affinity.bump_mood(6)
        lines = LINES.get(f"outfit_{key}") or LINES["outfit_change"]
        self.say(random.choice(lines), 4000)
        self._refresh_tray_menu()

    def _change_size(self, label: str):
        self.cfg["size"] = label
        self.cfg["size_pct"] = SIZE_PCTS[label]
        self.scale = SIZES[label]
        save_config(self.cfg)
        self._flat_cache.clear()
        self.rig.clear_cache()
        self._apply_size()
        self._refresh_tray_menu()

    def _toggle_voice(self, on: bool):
        self.cfg["tts"]["enabled"] = bool(on)
        self.tts.cfg["enabled"] = bool(on)
        save_config(self.cfg)
        if on:
            self.say("嗯，我会开口说话啦。", 3000)
        else:
            self.tts.stop()
            self._show_bubble("好吧……我先安静一会儿。", 3000)

    def _toggle_chime(self, on: bool):
        self.cfg["tools"]["hourly_chime"] = bool(on)
        save_config(self.cfg)

    def _toggle_autostart(self, on: bool):
        try:
            set_autostart(on)
            self.cfg["autostart"] = on
            save_config(self.cfg)
            self._refresh_tray_menu()
            self.say("开机也想第一时间见到你哦" if on else "好吧……自启关掉了", 3000)
        except Exception as e:
            print("autostart failed:", e)

    def _quit(self):
        self.affinity.save()
        save_config(self.cfg)
        self.tts.stop()
        if self.tray:
            self.tray.hide()
        self.bubble.hide()
        QApplication.quit()

    def _setup_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        pm = self._flat("idle")
        icon = QIcon(pm.scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation)) \
            if not pm.isNull() else QIcon()
        tray = QSystemTrayIcon(icon, self)
        tray.setContextMenu(self._build_menu())
        tray.setToolTip(f"小何炫桌宠 {APP_VERSION}")
        tray.activated.connect(
            lambda reason: self._show_pet() if reason == QSystemTrayIcon.DoubleClick else None)
        tray.show()
        self.tray = tray

    # ---------- AI 对话入口 ----------

    def _open_chat(self):
        if self._chat_win is not None and self._chat_win.isVisible():
            self._chat_win.activateWindow()
            self._chat_win.raise_()
            return
        self._chat_win = ChatWindow(self)
        self._chat_win.show()

    def _open_quick_ask(self):
        if self._quick_win is not None and self._quick_win.isVisible():
            self._quick_win.activateWindow()
            self._quick_win.raise_()
            return
        self._quick_win = QuickAskDialog(self)
        self._quick_win.show()

    def _open_memory(self):
        if self._mem_win is not None and self._mem_win.isVisible():
            self._mem_win.activateWindow()
            self._mem_win.raise_()
            return
        self._mem_win = MemoryWindow(self)
        self._mem_win.show()

    def _open_settings(self):
        if self._set_win is not None and self._set_win.isVisible():
            self._set_win.activateWindow()
            self._set_win.raise_()
            return
        self._set_win = SettingsDialog(self)
        self._set_win.show()

    def _on_quick_reply(self, reply, err):
        """快捷提问结果：由桌宠气泡回答"""
        if reply:
            self._set_state("happy", 2.0)
            self.say(reply, 5000)
        else:
            self.say(f"呜……出错了：{str(err)[:40]}", 4000)

    # ---------- 位置 ----------

    def _clamp_pos(self):
        """拖拽/改尺寸后钳制位置，保证至少留 60px 在屏幕内，避免把她拖丢"""
        geo = self.screen().availableGeometry()
        keep = 60
        x = max(geo.left() - self.width() + keep, min(self.x(), geo.right() - keep))
        y = max(geo.top() - self.height() + keep, min(self.y(), geo.bottom() - keep))
        if (x, y) != (self.x(), self.y()):
            self.move(x, y)

    def initial_place(self):
        geo = self.screen().availableGeometry()
        if self.cfg.get("x") is not None:
            x = max(geo.left(), min(self.cfg["x"], geo.right() - self.width()))
            y = max(geo.top(), min(self.cfg["y"], geo.bottom() - self.height()))
            self.move(x, y)
        else:
            self.move(geo.right() - self.width() - 60,
                      geo.bottom() - self.height() - 10)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    # 单实例保护：已有小雪在运行时直接退出，避免多开
    guard = QSharedMemory("XuanDesktopPet_SingleGuard")
    if not guard.create(1):
        sys.exit(0)

    pet = PetWidget()
    pet.initial_place()
    pet.show()
    pet._setup_tray()
    pet._check_greeting()

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
