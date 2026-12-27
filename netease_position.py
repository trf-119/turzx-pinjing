"""从网易云客户端自身窗口读取真实播放进度。

官方 3.1.46 的 SMTC 时间轴固定为 0，但界面底部的进度条由播放器真实位置绘制。
这里用 PrintWindow(PW_RENDERFULLCONTENT) 读取该窗口的完整合成画面，定位渐变已播放
线条的末端比例。只读像素，不注入、不修改客户端、不读取内存或账号数据。
"""
import ctypes
import threading
import time
from ctypes import wintypes

import cover_match
import numpy as np
import psutil

u = ctypes.windll.user32
g = ctypes.windll.gdi32
u.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
u.PrintWindow.argtypes = (wintypes.HWND, wintypes.HDC, wintypes.UINT)
u.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
u.IsWindow.argtypes = (wintypes.HWND,)
u.IsWindowVisible.argtypes = (wintypes.HWND,)
u.GetWindowDC.argtypes = (wintypes.HWND,)
u.GetWindowDC.restype = wintypes.HDC
u.GetWindowTextLengthW.argtypes = (wintypes.HWND,)
u.GetWindowTextLengthW.restype = ctypes.c_int
u.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
u.GetWindowTextW.restype = ctypes.c_int
u.ReleaseDC.argtypes = (wintypes.HWND, wintypes.HDC)
g.CreateCompatibleDC.argtypes = (wintypes.HDC,)
g.CreateCompatibleDC.restype = wintypes.HDC
g.CreateCompatibleBitmap.argtypes = (wintypes.HDC, ctypes.c_int, ctypes.c_int)
g.CreateCompatibleBitmap.restype = wintypes.HBITMAP
g.SelectObject.argtypes = (wintypes.HDC, wintypes.HGDIOBJ)
g.SelectObject.restype = wintypes.HGDIOBJ
g.DeleteObject.argtypes = (wintypes.HGDIOBJ,)
g.DeleteDC.argtypes = (wintypes.HDC,)
g.GetDIBits.argtypes = (wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
                       ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT)


class _BMIH(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


class NetEaseProgressProbe:
    def __init__(self):
        self._hwnd = 0
        self._lock = threading.Lock()
        self._last = (0.0, 0.0)  # fraction, monotonic read time
        self._last_change = 0.0
        self._reading = False
        self._last_signature = None
        self._pending = None  # (异常候选值, 连续确认次数)
        self._allow_jump_until = 0.0
        self._fresh = False

    def begin_track(self):
        """切歌后允许进度从新位置开始；只有明确的歌曲变化才清空连续性基线。"""
        with self._lock:
            self._last = (0.0, 0.0)
            self._last_change = 0.0
            self._pending = None
            # 切歌后的前几帧可能仍是旧封面的唱片重绘，给界面约 0.8 秒换代时间。
            self._allow_jump_until = time.monotonic() + .8

    def _find_window(self):
        pids = set()
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                if (proc.info.get("name") or "").lower() == "cloudmusic.exe":
                    pids.add(proc.pid)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        candidates = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        def callback(hwnd, _):
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value not in pids:
                return True
            length = u.GetWindowTextLengthW(hwnd)
            title = ""
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 2)
                u.GetWindowTextW(hwnd, buf, length + 2)
                title = buf.value.strip()
            rect = wintypes.RECT()
            u.GetWindowRect(hwnd, ctypes.byref(rect))
            w, h = rect.right - rect.left, rect.bottom - rect.top
            cls = ctypes.create_unicode_buffer(96)
            u.GetClassNameW(hwnd, cls, 96)
            visible = bool(u.IsWindowVisible(hwnd))
            track_title = " - " in title
            # 缩到托盘/桌面歌词后主窗会隐藏，IsWindowVisible=False，但
            # OrpheusBrowserHost 仍保留“歌曲 - 歌手”标题；icon/MiniPlayer
            # 这类辅助窗不能替代主窗的稳定身份。
            if w >= 600 and h >= 400 and (track_title or cls.value == "OrpheusBrowserHost"):
                candidates.append((w * h + (1 << 61 if visible else 0), hwnd))
            elif (u.IsIconic(hwnd) or cls.value.lower() == "icon") and track_title:
                candidates.append((10_000 + length, hwnd))
            return True

        u.EnumWindows(callback, 0)
        return max(candidates)[1] if candidates else 0

    def _capture(self, hwnd):
        rect = wintypes.RECT()
        u.GetWindowRect(hwnd, ctypes.byref(rect))
        w, h = rect.right - rect.left, rect.bottom - rect.top
        if w < 600 or h < 400:
            return None
        hdc = u.GetWindowDC(hwnd)
        if not hdc:
            return None
        mem = g.CreateCompatibleDC(hdc)
        bmp = g.CreateCompatibleBitmap(hdc, w, h)
        old = g.SelectObject(mem, bmp)
        try:
            if not u.PrintWindow(hwnd, mem, 2):
                return None
            header = _BMIH(ctypes.sizeof(_BMIH), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
            buf = ctypes.create_string_buffer(w * h * 4)
            lines = g.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(header), 0)
            if lines != h:
                return None
            return np.frombuffer(buf, dtype=np.uint8).reshape((h, w, 4))[:, :, :3]
        finally:
            g.SelectObject(mem, old)
            g.DeleteObject(bmp)
            g.DeleteDC(mem)
            u.ReleaseDC(hwnd, hdc)

    @staticmethod
    def _fraction(image):
        """寻找底部左侧渐变进度线，按真实轨道内部宽度返回已播放比例。"""
        if image is None:
            return None
        h, w, _ = image.shape
        # 网易云 3.x 的进度线位于底栏顶部（752 px 捕获约为 y=h-83；高 DPI
        # PrintWindow 的 2576×1408 捕获约为 y=h-90）。只扫描这条窄带，避免把
        # 歌词下划线、按钮或切歌过渡亮条当成进度。
        best = None
        for y in range(max(0, h - 98), max(0, h - 68)):
            row = image[y].astype(np.int16)
            # PrintWindow 两侧会包含透明黑边；先定位该行真正绘制的轨道内部。
            painted = np.flatnonzero(row.max(axis=1) > 5)
            if len(painted) < max(80, w // 2):
                continue
            left, right = int(painted[0]), int(painted[-1])
            track_width = right - left + 1
            interior = row[left:right + 1]
            # 以轨道右侧未填充区为底色，不使用可能落在圆角透明边的最后几像素。
            tail = max(12, min(track_width // 4, 160))
            base = np.median(interior[-tail:], axis=0)
            mask = np.abs(interior - base).sum(axis=1) > 10
            if not mask[0]:
                continue
            # 从轨道左端开始的连续亮色段就是已播放部分；右端其余部分接近底色。
            off = np.flatnonzero(~mask)
            end = int(off[0] - 1) if len(off) else track_width - 1
            run = end + 1
            # 透明黑边或边框亮线最多只有十余像素，真正进度至少占轨道 0.4%。
            if run < max(3, track_width // 250):
                continue
            if best is None or run > best[0]:
                best = (run, run / float(track_width))
        return best[1] if best else None

    def fraction(self):
        """返回 0..1；窗口被最小化、关闭或无法读取时返回 None。"""
        with self._lock:
            try:
                if not self._hwnd or not u.IsWindow(self._hwnd):
                    self._hwnd = self._find_window()
                if not self._hwnd:
                    return None
                # 隐藏到托盘或最小化后 PrintWindow 只会得到全黑画面；保留上次
                # 真实封面特征，由歌曲窗口标题与时间轴检查点继续维持显示。
                if not u.IsWindowVisible(self._hwnd) or u.IsIconic(self._hwnd):
                    self._reading = False
                    self._fresh = False
                    return None
                image = self._capture(self._hwnd)
                value = self._fraction(image)
                self._last_signature = cover_match.from_window(image) if image is not None else None
                self._fresh = image is not None and value is not None
                now = time.monotonic()
                if value is not None:
                    # 网易云窗口里偶尔会出现瞬时亮条或拖影，单次读数可能突然前进/后退。
                    # 正常播放时相邻采样只会小幅单调增加；异常值连续 5 次（约 1 秒）
                    # 一致才接受，既过滤误识别，也允许用户真实拖动进度。
                    if now >= self._allow_jump_until and self._last[0] > 0 and (value < self._last[0] - .003 or value > self._last[0] + .035):
                        if self._pending and abs(value - self._pending[0]) < .006:
                            self._pending = (value, self._pending[1] + 1)
                        else:
                            self._pending = (value, 1)
                        if self._pending[1] < 5:
                            self._reading = True
                            return self._last[0]
                    self._pending = None
                    # 进度线可能因界面重绘偶尔闪空：短时间保持上一次真实读数。
                    if value != self._last[0] or self._last_change <= 0:
                        self._last_change = now
                    self._last = (value, now)
                    self._reading = True
                    return value
                if now - self._last[1] < 2.5:
                    return self._last[0]
            except Exception:
                self._hwnd = 0
            self._reading = False
            self._fresh = False
            return None

    def artwork_signature(self):
        """最近一次真实窗口截图中网易云封面区域的灰度结构特征。"""
        with self._lock:
            return self._last_signature

    def window_title(self):
        """当前网易云主窗口标题；客户端重启后 HWND 失效会重新枚举并绑定。"""
        with self._lock:
            try:
                if not self._hwnd or not u.IsWindow(self._hwnd):
                    self._hwnd = self._find_window()
                if not self._hwnd:
                    return ""
                length = u.GetWindowTextLengthW(self._hwnd)
                if length <= 0:
                    return ""
                buf = ctypes.create_unicode_buffer(length + 2)
                u.GetWindowTextW(self._hwnd, buf, length + 2)
                return buf.value.strip()
            except Exception:
                self._hwnd = 0
                return ""

    def window_playing(self, max_gap=3.0):
        """进度线持续更新视为播放；超过 max_gap 秒未移动视为暂停。"""
        return (not self._reading) or self._last_change <= 0 or time.monotonic() - self._last_change < max_gap

    def playback_hint(self, max_gap=3.0):
        """最近一次真实像素采样给出的播放/暂停证据；窗口不可见时返回 None。"""
        with self._lock:
            if not self._fresh or self._last_change <= 0:
                return None
            return time.monotonic() - self._last_change < max_gap

    def progressed_since(self, stamp):
        """暂停被观察到之后，进度线是否又出现过新的真实变化。"""
        with self._lock:
            return self._fresh and self._last_change > stamp
