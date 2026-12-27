"""FPS do jogo em primeiro plano.

Fontes, em ordem de preferência:
1. PresentMon (Intel, MIT): mede pelos eventos de quadros do próprio Windows (ETW), sem entrar no jogo,
   então funciona em qualquer jogo e placa (inclusive o CS2, que bloqueia o RivaTuner). O Windows só
   libera essa medição para programas executados como administrador (o app original da TURZX faz o mesmo).
2. RivaTuner Statistics Server (vem com o MSI Afterburner): memória compartilhada "RTSSSharedMemoryV2",
   conforme o RTSSSharedMemory.h do SDK do RTSS.
"""
import ctypes
import os
import struct
import subprocess
import tempfile
import threading
import time
from ctypes import wintypes

import psutil

from paths import RES_DIR

# PresentMon 能测量任何持续呈递画面的前台程序。浏览器、视频和聊天软件也会
# 产生帧率，但它们不是游戏，不能触发“游戏战局”或占用 FPS 变量。
NON_GAME_APPS = {
    "piliplus", "msedge", "chrome", "firefox", "brave", "opera", "vivaldi", "msedgewebview2",
    "bilibili", "potplayer", "vlc", "mpv", "mpc-hc", "mpc-hc64", "mpc-be", "mpc-be64", "wmplayer",
    "cloudmusic", "qqmusic", "kugou", "kuwo", "spotify", "musicbee", "foobar2000",
    "chatgpt", "codex", "code", "weixin", "wechat", "qq", "tim", "discord", "telegram", "slack",
    "zoom", "teams", "ms-teams", "dingtalk", "feishu", "lark", "explorer", "searchhost",
    "applicationframehost", "systemsettings", "taskmgr", "notepad", "photos", "microsoft.photos",
    "notepad++", "winword", "excel", "powerpnt", "outlook", "wps", "wpp", "et", "wpspdf",
    "acrobat", "acrobatdc", "acrord32", "obs", "obs32", "obs64", "steam", "steamwebhelper",
    "epicgameslauncher", "battlenet", "launcher", "wegame", "mihoyolauncher", "hyp",
    "devenv", "idea64", "pycharm64", "webstorm64", "goland64", "windowsterminal", "cmd", "powershell",
}


def is_game_app(name):
    stem = os.path.splitext(os.path.basename(str(name or "").strip()))[0].lower()
    return bool(stem) and stem not in NON_GAME_APPS

_u32 = ctypes.WinDLL("user32")
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", _RECT), ("rcWork", _RECT), ("dwFlags", wintypes.DWORD)]


_u32.GetForegroundWindow.restype = wintypes.HWND
_u32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
_u32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(_RECT))
_u32.GetWindowRect.restype = wintypes.BOOL
_u32.IsZoomed.argtypes = (wintypes.HWND,)
_u32.IsZoomed.restype = wintypes.BOOL
_u32.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
_u32.MonitorFromWindow.restype = ctypes.c_void_p
_u32.GetMonitorInfoW.argtypes = (ctypes.c_void_p, ctypes.POINTER(_MONITORINFO))
_u32.GetMonitorInfoW.restype = wintypes.BOOL


def foreground_pid():
    hwnd = _u32.GetForegroundWindow()
    if not hwnd:
        return 0
    pid = wintypes.DWORD()
    _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def foreground_game_name():
    """FPS 不可用时，识别占据整个显示器的非黑名单前台程序作为游戏兜底。

    普通最大化窗口覆盖的是工作区而非整个显示器，且带有最大化样式，因此不会被误判；
    浏览器、播放器、聊天与办公程序即使全屏也被 is_game_app 排除。
    """
    hwnd = _u32.GetForegroundWindow()
    if not hwnd or _u32.IsZoomed(hwnd):
        return ""
    rect = _RECT()
    if not _u32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return ""
    monitor = _u32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    info = _MONITORINFO(cbSize=ctypes.sizeof(_MONITORINFO))
    if not monitor or not _u32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return ""
    screen_w = info.rcMonitor.right - info.rcMonitor.left
    screen_h = info.rcMonitor.bottom - info.rcMonitor.top
    if screen_w <= 0 or screen_h <= 0:
        return ""
    # 宽高都覆盖至少 98% 才是真全屏；普通窗口或仅宽度撑满不被当作游戏。
    if rect.right - rect.left < screen_w * .98 or rect.bottom - rect.top < screen_h * .98:
        return ""
    try:
        name = psutil.Process(foreground_pid()).name()
    except (psutil.Error, OSError):
        return ""
    if not is_game_app(name):
        return ""
    return os.path.splitext(name)[0]


# ---------------------------------------------------------------- PresentMon

PRESENTMON = os.path.join(RES_DIR, "tools", "PresentMon.exe")
SESSION = "TURZXStudio"
WINDOW_SECONDS = 2


class PresentMonSource:
    """Mede o FPS em janelas curtas: o PresentMon captura ~1 s, fecha o arquivo e o app lê.

    Ler a saída enquanto ele grava não funciona: pelo pipe os dados ficam presos no buffer, e o
    arquivo fica trancado até ele terminar."""

    def __init__(self, exe=PRESENTMON):
        self.exe = exe
        self.error = "" if os.path.isfile(exe) else "未找到 PresentMon"
        self.running = False
        self._latest = {}  # pid -> (instante, fps, ms, nome)
        self._lock = threading.Lock()
        self._proc = None
        self._stopped = False
        self.debug = {"ciclos": 0}
        if not self.error:
            threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        path = os.path.join(tempfile.gettempdir(), f"turzx-studio-presentmon-{os.getpid()}.csv")
        cmd = [self.exe, "--output_file", path, "--no_console_stats", "--stop_existing_session",
               "--session_name", SESSION, "--v1_metrics", "--no_track_input", "--exclude", "dwm.exe",
               "--timed", str(WINDOW_SECONDS), "--terminate_after_timed"]
        while not self._stopped:
            try:
                os.remove(path)
            except OSError:
                pass
            try:
                self._proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                                              creationflags=0x08000000)
                _, err = self._proc.communicate(timeout=WINDOW_SECONDS + 15)
            except (OSError, subprocess.TimeoutExpired) as e:
                self.stop()
                self.error, self.running = str(e), False
                time.sleep(5)
                continue
            self.debug.update(ciclos=self.debug["ciclos"] + 1, arquivo=path, existe=os.path.isfile(path),
                              stderr=(err or "").strip()[-300:])
            if not os.path.isfile(path):
                self.running = False
                if "access denied" in (err or "").lower():
                    self.error = "需要以管理员身份运行"
                    return  # sem permissão não adianta insistir; vale o RivaTuner
                self.error = (err or "").strip().splitlines()[-1] if (err or "").strip() else "PresentMon 未启动"
                time.sleep(5)
                continue
            try:
                self._parse(path)
                self.error, self.running = "", True
            except OSError as e:
                self.error, self.running = str(e), False
                time.sleep(2)

    def _parse(self, path):
        frames, names = {}, {}
        with open(path, encoding="utf-8-sig", errors="replace") as f:  # o PresentMon grava com BOM
            header = [c.strip().lower() for c in f.readline().split(",")]  # ex.: "msBetweenPresents"
            try:
                i_app, i_pid, i_ms = (header.index(c) for c in ("application", "processid", "msbetweenpresents"))
            except ValueError:
                self.debug["cabecalho"] = header[:12]
                return
            for line in f:
                parts = line.split(",")
                try:
                    pid, ms = int(parts[i_pid]), float(parts[i_ms])
                except (ValueError, IndexError):
                    continue
                if ms > 0:
                    frames.setdefault(pid, []).append(ms)
                    names[pid] = parts[i_app]
        now = time.monotonic()
        self.debug["processos"] = sorted(((names[p], p, len(m)) for p, m in frames.items()), key=lambda x: -x[2])[:6]
        self.debug["primeiro_plano"] = foreground_pid()
        with self._lock:
            for pid, ms in frames.items():
                if len(ms) >= 2:
                    avg = sum(ms) / len(ms)
                    self._latest[pid] = (now, round(1000 / avg), round(avg, 1), names[pid])

    def stop(self):
        self._stopped = True
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
        try:
            os.remove(os.path.join(tempfile.gettempdir(), f"turzx-studio-presentmon-{os.getpid()}.csv"))
        except OSError:
            pass

    def read(self):
        """FPS do processo em primeiro plano, da última janela de captura."""
        if not self.running:
            return {}
        with self._lock:
            hit = self._latest.get(foreground_pid())
        if not hit or time.monotonic() - hit[0] > 4:
            return {}
        _, fps, ms, name = hit
        if not is_game_app(name):
            return {}
        return {"fps": fps, "frametime": ms, "fps_app": os.path.splitext(name)[0], "fps_source": "PresentMon"}


# ---------------------------------------------------------------- RivaTuner (RTSS)

FILE_MAP_READ = 0x0004
SIGNATURE = 0x52545353  # 'RTSS'
MAX_PATH = 260
HEADER = struct.Struct("<5I")  # assinatura, versão, tamanho da entrada, offset e quantidade das entradas
ENTRY = struct.Struct(f"<I{MAX_PATH}s5I")  # pid, nome, flags, time0, time1, frames, frametime (µs)

_k32.OpenFileMappingW.restype = wintypes.HANDLE
_k32.OpenFileMappingW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
_k32.MapViewOfFile.restype = ctypes.c_void_p
_k32.MapViewOfFile.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t)
_k32.UnmapViewOfFile.argtypes = (ctypes.c_void_p,)
_k32.CloseHandle.argtypes = (wintypes.HANDLE,)
_k32.GetTickCount.restype = wintypes.DWORD


def rtss_running():
    h = _k32.OpenFileMappingW(FILE_MAP_READ, False, "RTSSSharedMemoryV2")
    if h:
        _k32.CloseHandle(h)
    return bool(h)


def read_rtss():
    handle = _k32.OpenFileMappingW(FILE_MAP_READ, False, "RTSSSharedMemoryV2")
    if not handle:
        return {}
    view = _k32.MapViewOfFile(handle, FILE_MAP_READ, 0, 0, 0)
    try:
        if not view:
            return {}
        sig, ver, entry_size, arr_offset, arr_count = HEADER.unpack(ctypes.string_at(view, HEADER.size))
        if sig != SIGNATURE or entry_size < ENTRY.size or arr_count > 1024:
            return {}
        data = ctypes.string_at(view + arr_offset, entry_size * arr_count)
    finally:
        if view:
            _k32.UnmapViewOfFile(view)
        _k32.CloseHandle(handle)

    now_ms = _k32.GetTickCount()  # o RTSS usa o mesmo relógio nos campos time0/time1
    fg = foreground_pid()
    best = None
    for i in range(arr_count):
        pid, name, _flags, t0, t1, frames, frametime = ENTRY.unpack_from(data, i * entry_size)
        if not pid or t1 <= t0 or not frames or (now_ms - t1) & 0xFFFFFFFF > 3000:
            continue
        app = os.path.splitext(os.path.basename(name.split(b"\0", 1)[0].decode("latin1")))[0]
        if not is_game_app(app):
            continue
        cand = (pid == fg, t1, {"fps": round(1000.0 * frames / (t1 - t0)), "frametime": round(frametime / 1000, 1),
                                "fps_app": app, "fps_source": "RivaTuner"})
        if best is None or cand[:2] > best[:2]:
            best = cand
    return best[2] if best else {}


# ---------------------------------------------------------------- fonte combinada

class FpsReader:
    def __init__(self):
        self.presentmon = PresentMonSource()

    def read(self):
        return self.presentmon.read() or read_rtss()

    def status(self):
        pm = self.presentmon
        if pm.running:
            return "PresentMon"
        return pm.error or "正在启动"
