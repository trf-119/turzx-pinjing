"""本地游戏助手：会话识别、帧率统计与最近游戏历史。

仅使用现有 PresentMon / RivaTuner / Afterburner FPS 读数，不读取游戏内存，
不需要 Steam 账号或 API Key。
"""
import json
import os
import threading
import time


def session_clock(seconds):
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def duration_text(seconds):
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    parts = []
    if hours:
        parts.append(f"{hours}小时")
    if minutes:
        parts.append(f"{minutes}分钟")
    if secs or not parts:
        parts.append(f"{secs}秒")
    return "".join(parts)


def _numeric(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


class GameAssistant:
    GRACE_SECONDS = 3.0
    SAMPLE_SECONDS = 0.45
    MAX_HISTORY = 20

    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self._active = None
        self._history = self._load()
        self._last_summary = None
        self._summary_until = 0.0

    def _load(self):
        try:
            with open(self.path, encoding="utf8") as f:
                data = json.load(f)
            return [x for x in data if isinstance(x, dict) and x.get("game")][:self.MAX_HISTORY] if isinstance(data, list) else []
        except (OSError, ValueError, TypeError):
            return []

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf8") as f:
                json.dump(self._history[:self.MAX_HISTORY], f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, self.path)
        except OSError:
            pass

    def _finish(self, mono, wall):
        active = self._active
        if not active:
            return
        duration = max(1, int(round(max(active["start"], active["last_seen"]) - active["start"])))
        entry = {"game": active["game"], "started_at": active["started_at"], "ended_at": int(wall),
                 "duration": duration, "avg_fps": round(active["sum"] / active["count"]) if active["count"] else 0,
                 "peak_fps": round(active["peak"]), "low_fps": round(active["low"]) if active["low"] is not None else 0}
        self._history.insert(0, entry)
        self._history = self._history[:self.MAX_HISTORY]
        self._save()
        self._last_summary = dict(entry, status="已结束")
        self._summary_until = mono + 8.0
        self._active = None

    def update(self, values, mono=None, wall=None, enabled=True):
        mono = time.monotonic() if mono is None else mono
        wall = time.time() if wall is None else wall
        fps = _numeric(values.get("fps"))
        game = str(values.get("fps_app") or "").strip()
        running = bool(enabled and fps is not None and game and game not in ("—", "-", "--"))
        with self._lock:
            if not enabled:
                self._finish(mono, wall)
                return
            if running:
                if not self._active or self._active["game"] != game:
                    self._finish(mono, wall)
                    self._active = {"game": game, "start": mono, "last_seen": mono, "started_at": int(wall),
                                    "sum": 0.0, "count": 0, "peak": 0.0, "low": None, "last_sample": -1e9}
                active = self._active
                active["last_seen"] = mono
                if mono - active["last_sample"] >= self.SAMPLE_SECONDS:
                    active["sum"] += fps
                    active["count"] += 1
                    active["peak"] = max(active["peak"], fps)
                    active["low"] = fps if active["low"] is None else min(active["low"], fps)
                    active["last_sample"] = mono
            elif self._active and mono - self._active["last_seen"] >= self.GRACE_SECONDS:
                self._finish(mono, wall)

    def snapshot(self, mono=None):
        mono = time.monotonic() if mono is None else mono
        with self._lock:
            recent = [dict(x) for x in self._history[:8]]
            if self._active:
                active = self._active
                elapsed = max(0, int(round(max(active["last_seen"], mono) - active["start"])))
                return {"status": "游戏中", "active": True, "name": active["game"], "elapsed": session_clock(elapsed),
                        "elapsed_seconds": elapsed, "started_at": time.strftime("%H:%M", time.localtime(active["started_at"])),
                        "avg_fps": round(active["sum"] / active["count"]) if active["count"] else 0,
                        "peak_fps": round(active["peak"]), "low_fps": round(active["low"]) if active["low"] is not None else 0,
                        "recent": recent}
            if self._last_summary and mono < self._summary_until:
                item = dict(self._last_summary)
                return {"status": "刚刚结束", "active": False, "name": item["game"], "elapsed": session_clock(item["duration"]),
                        "elapsed_seconds": item["duration"], "started_at": time.strftime("%H:%M", time.localtime(item["started_at"])),
                        "avg_fps": item["avg_fps"], "peak_fps": item["peak_fps"], "low_fps": item["low_fps"], "recent": recent}
            return {"status": "待机", "active": False, "name": "", "elapsed": "00:00:00", "elapsed_seconds": 0,
                    "started_at": "--:--", "avg_fps": 0, "peak_fps": 0, "low_fps": 0, "recent": recent}

    def values(self, mono=None):
        data = self.snapshot(mono)
        recent_names = " · ".join(dict.fromkeys(x.get("game", "") for x in data["recent"][:3] if x.get("game")))
        recent_text = " · ".join(f"{x['game']} {duration_text(x.get('duration', 0))}" for x in data["recent"][:3])
        return {
            "game_assistant_status": data["status"], "game_session_name": data["name"],
            "game_session_elapsed": data["elapsed"], "game_session_elapsed_seconds": data["elapsed_seconds"],
            "game_session_elapsed_text": duration_text(data["elapsed_seconds"]),
            "game_session_start": data["started_at"], "game_session_fps_avg": data["avg_fps"],
            "game_session_fps_peak": data["peak_fps"], "game_session_fps_low": data["low_fps"],
            "game_recent_games": recent_names, "game_recent_summary": recent_text,
        }

    def finish(self, mono=None, wall=None):
        with self._lock:
            self._finish(time.monotonic() if mono is None else mono, time.time() if wall is None else wall)
