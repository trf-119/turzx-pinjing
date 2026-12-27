"""读取本机 Steam 客户端公开落盘数据。

只读 Steam 安装目录、库目录 appmanifest_*.acf 与用户 localconfig.vdf，
不读取账号密码、不修改 Steam、不访问私有接口。Steam 未运行时也能读取最近游戏。
"""
import glob
import os
import re
import threading
import time

_TOKEN = re.compile(r'"(?P<q>(?:\\.|[^"\\])*)"|(?P<b>[{}])|(?P<w>//[^\n]*|[^\s{}]+)', re.M)


def parse_vdf(text):
    tokens = []
    for match in _TOKEN.finditer(str(text or "")):
        if match.group("q") is not None:
            value = match.group("q").replace('\\"', '"').replace("\\\\", "\\")
            tokens.append(("v", value))
        elif match.group("b") is not None:
            tokens.append(("b", match.group("b")))
        else:
            word = match.group("w")
            if not word.startswith("//"):
                tokens.append(("v", word))
    position = 0

    def block():
        nonlocal position
        out = {}
        while position < len(tokens):
            kind, key = tokens[position]
            position += 1
            if kind == "b" and key == "}":
                break
            if kind != "v" or position >= len(tokens):
                continue
            next_kind, next_value = tokens[position]
            position += 1
            if next_kind == "b" and next_value == "{":
                out[key] = block()
            else:
                out[key] = next_value
        return out

    return block()


def _int(value, default=0):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def steam_root():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            path = winreg.QueryValueEx(key, "SteamPath")[0]
            if path and os.path.isdir(path):
                return os.path.normpath(path)
    except (OSError, ImportError):
        pass
    candidates = [os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Steam"),
                  os.path.join(os.environ.get("ProgramFiles", ""), "Steam")]
    return next((os.path.normpath(p) for p in candidates if p and os.path.isdir(p)), "")


def _read(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def _libraries(root):
    paths = []
    candidates = [os.path.join(root, "steamapps", "libraryfolders.vdf"),
                  os.path.join(root, "config", "libraryfolders.vdf")]
    for file in candidates:
        try:
            data = parse_vdf(_read(file)).get("libraryfolders", {})
        except OSError:
            continue
        for value in data.values():
            path = value.get("path", "") if isinstance(value, dict) else value
            path = os.path.normpath(path) if isinstance(path, str) and path else ""
            if path and os.path.isdir(path) and path not in paths:
                paths.append(path)
    if os.path.isdir(os.path.join(root, "steamapps")) and root not in paths:
        paths.insert(0, root)
    return paths


def _installed(libraries):
    games = {}
    for library in libraries:
        for manifest in glob.glob(os.path.join(library, "steamapps", "appmanifest_*.acf")):
            try:
                state = parse_vdf(_read(manifest)).get("AppState", {})
            except OSError:
                continue
            appid = str(state.get("appid") or "").strip()
            name = str(state.get("name") or "").strip()
            if not appid.isdigit() or not name:
                continue
            games[appid] = {"appid": appid, "name": name, "install_dir": str(state.get("installdir") or ""),
                            "size_gb": round(_int(state.get("SizeOnDisk")) / 1_000_000_000, 2),
                            "last_updated": _int(state.get("LastUpdated")), "library": library}
    return games


def _playtime_text(seconds):
    seconds = _int(seconds)
    if seconds <= 0:
        return ""
    hours = seconds / 3600.0
    if hours >= 1:
        return f"{hours:.1f} 小时"
    return f"{max(1, round(seconds / 60))} 分钟"


def _login_account(root):
    try:
        tree = parse_vdf(_read(os.path.join(root, "config", "loginusers.vdf")))
        users = tree.get("users", {})
        rows = [(info.get("MostRecent") == "1", steamid) for steamid, info in users.items()
                if isinstance(info, dict) and str(steamid).isdigit()]
        rows.sort(reverse=True)
        return rows[0][1] if rows else ""
    except (OSError, ValueError, TypeError):
        return ""


def read_steam_data(root=None):
    root = root or steam_root()
    if not root or not os.path.isdir(root):
        return {"available": False, "root": "", "installed_count": 0, "recent": [], "libraries": [], "account_id": ""}
    libraries = _libraries(root)
    installed = _installed(libraries)
    recent = []
    best = None
    for account in glob.glob(os.path.join(root, "userdata", "*", "config", "localconfig.vdf")):
        try:
            stamp = os.path.getmtime(account)
        except OSError:
            continue
        if best is None or stamp > best[0]:
            best = (stamp, account)
    if best:
        try:
            tree = parse_vdf(_read(best[1]))
            apps = tree.get("UserLocalConfigStore", {}).get("Software", {}).get("Valve", {}).get("Steam", {}).get("apps", {})
            for appid, info in apps.items():
                if not str(appid).isdigit() or not isinstance(info, dict):
                    continue
                last_played = _int(info.get("LastPlayed"))
                if last_played <= 0:
                    continue
                meta = installed.get(str(appid), {})
                seconds = _int(info.get("Playtime") or info.get("PlaytimeForever"))
                recent.append({"appid": str(appid), "name": meta.get("name") or f"Steam App {appid}",
                               "last_played": last_played,
                               "last_played_text": time.strftime("%m-%d %H:%M", time.localtime(last_played)),
                               "playtime_seconds": seconds, "playtime_text": _playtime_text(seconds),
                               "installed": bool(meta)})
        except (OSError, ValueError, TypeError):
            pass
    recent.sort(key=lambda x: x["last_played"], reverse=True)
    return {"available": bool(libraries or installed or recent), "root": root, "libraries": libraries,
            "installed_count": len(installed), "recent": recent[:12], "account_id": _login_account(root)}


class SteamReader:
    def __init__(self, interval=60, reader=read_steam_data):
        self._interval = interval
        self._reader = reader
        self._lock = threading.Lock()
        self._data = {"available": False, "root": "", "installed_count": 0, "recent": [], "libraries": [], "account_id": ""}
        self._error = ""
        self._stop = threading.Event()
        threading.Thread(target=self._loop, name="steam-local-data", daemon=True).start()

    def _loop(self):
        while not self._stop.is_set():
            self.refresh()
            self._stop.wait(self._interval)

    def refresh(self):
        try:
            data = self._reader()
            with self._lock:
                self._data, self._error = data, ""
        except Exception as exc:
            with self._lock:
                self._error = str(exc)
        return self.snapshot()

    def snapshot(self):
        with self._lock:
            return dict(self._data, error=self._error)

    def values(self):
        data = self.snapshot()
        recent = data.get("recent") or []
        first = recent[0] if recent else {}
        return {"steam_status": "已连接" if data.get("available") else "未检测到 Steam 游戏库",
                "steam_recent_game": first.get("name", ""), "steam_recent_playtime": first.get("playtime_text", ""),
                "steam_recent_summary": " · ".join(x.get("name", "") for x in recent[:3]),
                "steam_installed_count": data.get("installed_count", 0)}

    def stop(self):
        self._stop.set()
