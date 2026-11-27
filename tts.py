# -*- coding: utf-8 -*-
"""Breeze TTS：合成 + 播放 + 口型包络

接口：POST {base_url}/text-to-speech/{voice_id}?output_format=wav_24000
      body: {text, model_id, language_code, instructions, voice_settings}
      返回 audio/wav

口型原理：不用 QAudioProbe（本机拿不到缓冲），而是在合成后本地解析 WAV，
预先算出 20fps 的 RMS 能量包络；播放时按 player.position() 取对应帧。
"""
import hashlib
import json
import os
import threading
import wave

import requests
from PyQt5.QtCore import QObject, QUrl, pyqtSignal
from PyQt5.QtMultimedia import QMediaPlayer, QMediaContent

try:
    import numpy as np
except Exception:
    np = None

ENV_FPS = 20  # 包络每秒帧数


class TTSEngine(QObject):
    speech_started = pyqtSignal(str)
    speech_finished = pyqtSignal()
    speech_failed = pyqtSignal(str)
    _ready_to_play = pyqtSignal(str, str)   # (path, text) 跨线程投递

    def __init__(self, cfg: dict, cache_dir: str, parent=None):
        super().__init__(parent)
        self.cfg = cfg or {}
        self.cache_dir = cache_dir
        os.makedirs(cache_dir, exist_ok=True)

        self._playing = False
        self._stop_flag = False
        self._envelope = []      # 0~1 能量序列
        self._env_duration = 0.0

        self.player = QMediaPlayer(self)
        self.player.stateChanged.connect(self._on_state)
        self.player.setVolume(int(100 * float(self.cfg.get("volume", 1.0))))

        self._ready_to_play.connect(self._play_on_main)

    # ---------- 状态 ----------

    @property
    def available(self) -> bool:
        return bool(self.cfg.get("api_key") and self.cfg.get("voice_id"))

    def is_enabled(self) -> bool:
        return self.available and self.cfg.get("enabled", True)

    @property
    def speaking(self) -> bool:
        return self._playing

    def stop(self):
        self._stop_flag = True
        self.player.stop()
        self._playing = False

    def current_level(self) -> float:
        """当前口型开合 0~1（按播放进度取包络帧）"""
        if not self._playing or not self._envelope:
            return 0.0
        pos = self.player.position() / 1000.0
        idx = int(pos * ENV_FPS)
        if idx < 0 or idx >= len(self._envelope):
            return 0.0
        return self._envelope[idx]

    # ---------- 合成 ----------

    def _cache_path(self, text: str) -> str:
        k = hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]
        return os.path.join(self.cache_dir, f"{k}.wav")

    def _synthesize(self, text: str) -> str:
        path = self._cache_path(text)
        if os.path.exists(path) and os.path.getsize(path) > 2000:
            return path

        base = self.cfg["base_url"].rstrip("/")
        url = f"{base}/text-to-speech/{self.cfg['voice_id']}"
        payload = {
            "text": text,
            "model_id": self.cfg.get("model", "breeze-tts-2"),
            "language_code": self.cfg.get("language", "zh"),
        }
        if self.cfg.get("instructions"):
            payload["instructions"] = self.cfg["instructions"]
        vs = {}
        if self.cfg.get("speed") is not None:
            vs["speed"] = float(self.cfg["speed"])
        if self.cfg.get("volume") is not None:
            vs["volume"] = float(self.cfg["volume"])
        if vs:
            payload["voice_settings"] = vs

        r = requests.post(
            url,
            params={"output_format": "wav_24000"},
            headers={"Authorization": f"Bearer {self.cfg['api_key']}",
                     "Content-Type": "application/json"},
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            timeout=120,
        )
        if r.status_code != 200:
            raise RuntimeError(f"TTS HTTP {r.status_code}: {r.text[:200]}")
        if not r.headers.get("Content-Type", "").startswith("audio"):
            raise RuntimeError(f"TTS 返回非音频: {r.text[:200]}")

        tmp = path + ".part"
        with open(tmp, "wb") as f:
            f.write(r.content)
        os.replace(tmp, path)
        return path

    def speak(self, text: str) -> bool:
        if not self.is_enabled() or not text:
            return False
        self.stop()
        self._stop_flag = False

        def worker():
            try:
                path = self._synthesize(text)
                env, dur = self._build_envelope(path)
            except Exception as e:
                if not self._stop_flag:
                    self.speech_failed.emit(str(e))
                return
            if self._stop_flag:
                return
            self._envelope, self._env_duration = env, dur
            self._ready_to_play.emit(path, text)

        threading.Thread(target=worker, daemon=True).start()
        return True

    @staticmethod
    def _build_envelope(path: str):
        """解析 WAV，算出 ENV_FPS 的能量包络"""
        if np is None:
            return [], 0.0
        try:
            with wave.open(path, "rb") as w:
                rate = w.getframerate()
                nch = w.getnchannels()
                sw = w.getsampwidth()
                frames = w.readframes(w.getnframes())
        except Exception:
            return [], 0.0
        if sw != 2 or not frames:
            return [], 0.0
        arr = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        if nch > 1:
            arr = arr.reshape(-1, nch).mean(axis=1)
        dur = arr.size / float(rate)
        step = max(1, int(rate / ENV_FPS))
        env = []
        for i in range(0, arr.size, step):
            seg = arr[i:i + step]
            if seg.size == 0:
                continue
            rms = float(np.sqrt(np.mean(seg ** 2)))
            env.append(rms)
        if not env:
            return [], dur
        peak = max(env)
        if peak <= 1e-6:
            return [], dur
        # 归一化并做轻微 gamma，让口型更有起伏
        env = [min(1.0, (v / peak) ** 0.65) for v in env]
        return env, dur

    def _play_on_main(self, path: str, text: str):
        self.player.setMedia(QMediaContent(QUrl.fromLocalFile(os.path.abspath(path))))
        self.player.play()
        self._playing = True
        self.speech_started.emit(text)

    def _on_state(self, state):
        if state == QMediaPlayer.StoppedState and self._playing:
            self._playing = False
            self.speech_finished.emit()
