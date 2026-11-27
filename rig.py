# -*- coding: utf-8 -*-
"""伪 Live2D 骨架渲染

分层素材（assets/rig/<outfit>/）：
  body.png        完整立绘（底层）
  head.png        头顶到脖子区域，底边软渐变（可独立旋转/位移）
  head_blink.png  同上但闭眼

可驱动参数：
  breath   呼吸（-1~1）
  tilt     头部倾角（度）
  dx / dy  头部微位移（像素，按缩放后尺寸）
  mouth    口型开合（0~1）
  blink    是否闭眼
"""
import json
import math
import os

from PyQt5.QtCore import Qt, QRectF
from PyQt5.QtGui import QPixmap, QTransform, QPainterPath, QColor

BASE_H = 600
CUT_RATIO = 0.40        # 与 build_layers.py 一致
# 口型兜底坐标（真实坐标由 assets/rig/mouth.json 提供，按衣服区分）
MOUTH_X_RATIO = 0.512
MOUTH_Y_RATIO = 0.356


class Rig:
    def __init__(self, rig_dir: str):
        self.rig_dir = rig_dir
        self._src = {}
        self._scaled = {}
        self._mouth = self._load_mouth()

    def _load_mouth(self) -> dict:
        p = os.path.join(self.rig_dir, "mouth.json")
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def mouth_of(self, outfit: str):
        d = self._mouth.get(outfit)
        if not d:
            return MOUTH_X_RATIO, MOUTH_Y_RATIO
        return float(d.get("x", MOUTH_X_RATIO)), float(d.get("y", MOUTH_Y_RATIO))

    # ---------- 素材 ----------

    def available(self, outfit: str) -> bool:
        return os.path.exists(os.path.join(self.rig_dir, outfit, "head.png"))

    def _source(self, outfit: str, name: str) -> QPixmap:
        key = (outfit, name)
        if key not in self._src:
            p = os.path.join(self.rig_dir, outfit, f"{name}.png")
            self._src[key] = QPixmap(p) if os.path.exists(p) else QPixmap()
        return self._src[key]

    def _scaled_pm(self, outfit: str, name: str, facing: int, scale: float) -> QPixmap:
        key = (outfit, name, facing, scale)
        if key in self._scaled:
            return self._scaled[key]
        pm = self._source(outfit, name)
        if pm.isNull():
            return pm
        if facing < 0:
            pm = pm.transformed(QTransform().scale(-1, 1), Qt.SmoothTransformation)
        h = max(1, int(pm.height() * scale))
        w = max(1, int(pm.width() * scale))
        pm = pm.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self._scaled[key] = pm
        return pm

    def clear_cache(self):
        self._scaled.clear()

    def measure(self, outfit: str, scale: float):
        """返回缩放后尺寸 (w, h)"""
        pm = self._scaled_pm(outfit, "body", 1, scale)
        return pm.width(), pm.height()

    # ---------- 绘制 ----------

    def draw(self, painter, outfit: str, facing: int, scale: float,
             origin_x: int, origin_y: int, p: dict):
        body = self._scaled_pm(outfit, "body", facing, scale)
        if body.isNull():
            return
        w, h = body.width(), body.height()
        cx = origin_x + w / 2.0
        bottom = origin_y + h

        breath = p.get("breath", 0.0)
        tilt = p.get("tilt", 0.0)
        hdx = p.get("dx", 0.0) * h / BASE_H
        hdy = p.get("dy", 0.0) * h / BASE_H
        mouth = p.get("mouth", 0.0)
        blink = p.get("blink", False)

        painter.save()
        painter.setRenderHint(painter.SmoothPixmapTransform, True)

        # 1) 身体：以底边中心为锚点做呼吸缩放
        sx = 1.0 + 0.010 * breath
        sy = 1.0 + 0.020 * breath
        t = QTransform()
        t.translate(cx, bottom)
        t.scale(sx, sy)
        t.translate(-cx, -bottom)
        painter.setTransform(t, False)
        painter.drawPixmap(int(origin_x), int(origin_y), body)

        # 2) 头部：绕脖子枢轴旋转 + 微位移 + 轻微剪切（模拟发丝摆动）
        # 闭眼帧由本图就地压扁眼睛生成（同一张底图），不存在尺寸跳变
        head = self._scaled_pm(outfit, "head_blink" if blink else "head",
                               facing, scale)
        if head.isNull():
            head = self._scaled_pm(outfit, "head", facing, scale)
        pivot_x = origin_x + w / 2.0
        pivot_y = origin_y + h * CUT_RATIO

        ht = QTransform()
        ht.translate(pivot_x + hdx, pivot_y + hdy)
        ht.rotate(tilt)
        ht.shear(0.022 * math.sin(math.radians(tilt)), 0)
        ht.translate(-pivot_x, -pivot_y)
        painter.setTransform(t, False)   # 保留身体的呼吸缩放
        painter.setTransform(ht * t, False)
        painter.drawPixmap(int(origin_x), int(origin_y), head)

        # 3) 口型（跟随头部变换）
        if mouth > 0.02:
            self._draw_mouth(painter, outfit, w, h, origin_x, origin_y, facing, mouth)

        painter.restore()

    def _draw_mouth(self, painter, outfit, w, h, ox, oy, facing, mouth):
        rx, ry = self.mouth_of(outfit)
        mx_ratio = rx if facing > 0 else (1.0 - rx)
        mx = ox + w * mx_ratio
        my = oy + h * ry
        mw = w * 0.032
        mh = h * (0.004 + 0.030 * min(1.0, mouth))
        # 上缘贴着唇线，向下张开（更像张嘴而不是盖住嘴）
        top = my - mh * 0.18
        path = QPainterPath()
        path.addEllipse(QRectF(mx - mw / 2, top, mw, mh))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(150, 84, 88, 235))
        painter.drawPath(path)
        # 口腔内部暗色
        inner = QPainterPath()
        inner.addEllipse(QRectF(mx - mw * 0.30, top + mh * 0.22,
                                mw * 0.60, mh * 0.50))
        painter.setBrush(QColor(92, 44, 50, 225))
        painter.drawPath(inner)
