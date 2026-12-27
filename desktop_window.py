"""独立的 TURZX 屏境桌面窗口。

复用系统已有的 Microsoft Edge / Chrome / Brave，以 Chromium 应用模式打开本机工作台：
独立任务栏图标、无地址栏、无标签页、无扩展，使用单独的窗口配置目录，
不会混入用户日常浏览器的标签或登录状态。找不到兼容浏览器时回退系统默认浏览器。
"""
import ctypes
import os
import shutil
import subprocess
import webbrowser

from paths import DATA_DIR

PROFILE_DIR = os.path.join(DATA_DIR, "desktop-window")
_BROWSER_NAMES = ("msedge.exe", "chrome.exe", "brave.exe")


def _browser_candidates():
    """按 Windows 安装目录与 App Paths 注册表枚举 Chromium 内核浏览器。"""
    roots = [os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""),
             os.environ.get("LOCALAPPDATA", "")]
    rel = {"msedge.exe": (r"Microsoft\Edge\Application",),
           "chrome.exe": (r"Google\Chrome\Application",),
           "brave.exe": (r"BraveSoftware\Brave-Browser\Application",)}
    for name in _BROWSER_NAMES:
        for root in roots:
            if root:
                for folder in rel[name]:
                    yield os.path.join(root, folder, name)
    try:
        import winreg
    except ImportError:
        return
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for name in _BROWSER_NAMES:
            try:
                with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{name}") as key:
                    value, _kind = winreg.QueryValueEx(key, None)
                    if value:
                        yield os.path.expandvars(str(value).strip('"'))
            except OSError:
                continue


def find_app_browser():
    seen = set()
    for path in _browser_candidates():
        norm = os.path.normcase(os.path.abspath(path))
        if norm not in seen and os.path.isfile(path):
            return path
        seen.add(norm)
    for name in ("msedge", "chrome", "brave"):
        found = shutil.which(name)
        if found:
            return found
    return ""


def _window_placement():
    """依据 Windows 可用工作区居中，避开任务栏并适配较小屏幕。"""
    class Rect(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                    ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

    rect = Rect()
    try:
        ok = ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
    except (AttributeError, OSError):
        ok = 0
    if ok:
        left, top, right, bottom = rect.left, rect.top, rect.right, rect.bottom
    else:
        left = top = 0
        right, bottom = ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)
    work_w, work_h = max(1, right - left), max(1, bottom - top)
    width = max(860, min(1440, max(640, work_w - 72)))
    height = max(620, min(920, max(560, work_h - 72)))
    width, height = min(width, work_w), min(height, work_h)
    return width, height, left + max(0, (work_w - width) // 2), top + max(0, (work_h - height) // 2)


def open_desktop_window(url, profile_dir=None):
    """打开无浏览器外框的独立窗口；成功返回浏览器路径，找不到时返回空字符串。"""
    exe = find_app_browser()
    if not exe:
        return ""
    profile = profile_dir or PROFILE_DIR
    os.makedirs(profile, exist_ok=True)
    width, height, x, y = _window_placement()
    args = [exe, f"--app={url}", f"--user-data-dir={profile}", f"--window-size={width},{height}",
            f"--window-position={x},{y}", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", "--disable-sync", "--disable-background-mode", "--disable-translate"]
    if os.path.basename(exe).lower() == "msedge.exe":
        args.append("--disable-features=msEdgeFirstRunExperience,msEdgeSidebarV2")
    subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     close_fds=True, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
                     | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    return exe


def open_editor(url, use_system_browser=False):
    """默认启动独立窗口；无兼容浏览器或显式指定时回退到系统默认浏览器。"""
    if not use_system_browser:
        try:
            if open_desktop_window(url):
                return "app-window"
        except OSError as exc:
            print(f"独立窗口启动失败，改用系统浏览器：{exc}")
    webbrowser.open(url)
    return "system-browser"
