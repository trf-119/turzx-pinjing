"""TURZX 屏境（作者 Niku）: 本地编辑器服务 + 副屏引擎 + 系统托盘。

Uso: python app.py [--background] [--no-browser] [--system-browser] [--no-tray]
  --background  inicia sem abrir o editor (usado ao iniciar com o Windows)
  默认打开无地址栏、无标签页的独立桌面窗口；--system-browser 可临时改用系统浏览器。
"""
import copy
import ctypes
import io
import json
import mimetypes
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import autostart
import ai_theme
import renderer
import theme_ops
import themes
from engine import Engine, editor_preview_values, save_config
from paths import ASSETS_DIR, CONFIG_PATH, DATA_DIR, DEVICE_CACHE, LOG_PATH, MEDIA_DIR, WEB_DIR, ensure_data_dir
from PIL import Image
from sensors import CATALOG
from version import VERSION
from desktop_window import open_editor

HOST, PORT = "127.0.0.1", 8777
MEDIA_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".mp4", ".mkv", ".webm", ".mov", ".avi"}

engine = None  # criado em main()
STATE = {"admin": autostart.is_admin(), "admin_task": False, "admin_pending": False, "admin_error": "",
         "boot_task": False}
RESTART_ELEVATED = QUIT_APP = None  # definidos em main()
_JPEG_CACHE = {"frame": None, "data": b""}
_JPEG_CACHE_LOCK = threading.Lock()


def preview_jpeg_data(img):
    """一帧只编码一次高清 JPEG；网页实时画面与当前屏普通预览共享结果。"""
    with _JPEG_CACHE_LOCK:
        if _JPEG_CACHE["frame"] is img and _JPEG_CACHE["data"]:
            return _JPEG_CACHE["data"]
        # 副屏仍是原生 800×480 或竖屏 480×800；网页按相同宽高比输出 2 倍像素密度，竖屏绝不拉伸成横图。
        target = (960, 1600) if img.height > img.width else (1600, 960)
        preview = img if img.size == target else img.resize(target, Image.Resampling.BICUBIC)
        buf = io.BytesIO()
        preview.save(buf, "JPEG", quality=88, subsampling=0, optimize=False)
        data = buf.getvalue()
        _JPEG_CACHE["frame"], _JPEG_CACHE["data"] = img, data
        return data


def media_list():
    return sorted(f for f in os.listdir(MEDIA_DIR) if os.path.splitext(f)[1].lower() in MEDIA_EXT)


def safe_name(name):
    name = os.path.basename(urllib.parse.unquote(name or ""))
    name = re.sub(r"[^\w.\- ()]", "_", name).strip()
    return name if os.path.splitext(name)[1].lower() in MEDIA_EXT else None


BACKUP_FORMAT = "turzx-studio-backup"
BACKUP_MACHINE_KEYS = ("port", "ffmpeg", "lhm_url", "autostart", "turzx_dir", "ai_api_key")


def validate_config_structure(source, label="配置"):
    """校验完整配置结构；网页保存和备份导入共用，避免半截 JSON 进入引擎。"""
    if not isinstance(source, dict):
        raise ValueError(f"{label}缺少配置对象")
    if not isinstance(source.get("settings"), dict) or not isinstance(source.get("skins"), dict) or not isinstance(source.get("screens"), list):
        raise ValueError(f"{label}结构不完整，需要 settings、skins、screens")
    if len(source["screens"]) > 500 or len(source["skins"]) > 300:
        raise ValueError(f"{label}规模超出安全限制")
    if not source["skins"] or not source["screens"]:
        raise ValueError(f"{label}不能没有皮肤或屏幕")
    for skin in source["skins"].values():
        if not isinstance(skin, dict):
            raise ValueError(f"{label}的皮肤数据格式错误")
    for screen in source["screens"]:
        if not isinstance(screen, dict) or not isinstance(screen.get("widgets", []), list):
            raise ValueError(f"{label}的屏幕或控件数据格式错误")
    if "custom_themes" in source and not isinstance(source["custom_themes"], dict):
        raise ValueError(f"{label}的自定义主题数据格式错误")
    cfg = copy.deepcopy(source)
    cfg.setdefault("custom_themes", {})
    return cfg


def validate_backup_config(payload, current):
    """校验导入备份并返回可应用配置；保留当前机器的串口/ffmpeg/自启动等设置。"""
    if isinstance(payload, dict) and payload.get("format") == BACKUP_FORMAT:
        if payload.get("version") != 1:
            raise ValueError("不支持的备份版本")
        source = payload.get("config")
    else:
        source = payload
    cfg = validate_config_structure(source, "备份文件")
    for key in BACKUP_MACHINE_KEYS:
        if key in current.get("settings", {}):
            cfg["settings"][key] = copy.deepcopy(current["settings"][key])
    return cfg


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, body, ctype="application/json; charset=utf-8", code=200):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf8")
        elif isinstance(body, str):
            body = body.encode("utf8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            pass  # 浏览器切换标签/关闭实时预览时的正常断连，不写异常堆栈污染日志

    def _png(self, img):
        buf = io.BytesIO()
        img.save(buf, "PNG", compress_level=1)
        self._send(buf.getvalue(), "image/png")

    def _jpeg(self, img):
        """轻量预览帧：编码不到 1 ms，不会和副屏的 30 帧输出争抢 GIL。"""
        self._send(preview_jpeg_data(img), "image/jpeg")

    def _body(self):
        return self.rfile.read(int(self.headers.get("Content-Length", 0)))

    def _status(self):
        values = engine.sensors.snapshot()
        values.update(engine.weather.values)
        values.update(engine.music.snapshot())
        # 单独的网页编辑示例通道；真实 values 与实体屏完全不受影响。
        editor_values = editor_preview_values(values)
        # 音乐分析数值仅供律动绘制与颜色联动内部使用，不再作为可插入变量公开。
        for key in ("music_level", "music_bass", "music_mid", "music_treble"):
            values.pop(key, None)
        return {"status": engine.status, "current": engine.current, "pinned": engine.pinned, "values": values, "editor_values": editor_values,
                "scene_auto": engine.status.get("scene_auto", ""),
                "wallpaper": engine._wallpaper, "wallpaper_error": engine._wallpaper_error,
                "video_errors": engine.video_errors, "timing": engine.timing, **STATE}

    def _device_info(self):
        def query(lcd):
            breakdown = lcd.storage_breakdown()
            store, (total, used, free) = lcd.active_storage()
            files = lcd.list_videos()
            return {"files": files, "sizes": {f: lcd.file_size(f) for f in files},
                    "total_kb": total, "used_kb": used, "free_kb": free,
                    "store": store, "flash_kb": list(breakdown["flash"]), "sd_kb": list(breakdown["sd"])}
        info = engine.device_call(query, timeout=30)
        ours = set(os.listdir(DEVICE_CACHE)) if os.path.isdir(DEVICE_CACHE) else set()
        info["ours"] = [f for f in info["files"] if f in ours]
        return info

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(url.query)
        path = url.path
        if path == "/":
            path = "/index.html"
        if path == "/favicon.ico":
            icon = os.path.join(ASSETS_DIR, "icon.ico")
            if os.path.isfile(icon):
                with open(icon, "rb") as f:
                    return self._send(f.read(), "image/x-icon")
        if path == "/api/state":
            return self._send({"version": VERSION, "config": engine.cfg, "catalog": CATALOG, "fonts": renderer.list_fonts(),
                               "media": media_list(), "ffmpeg": bool(engine.media.ffmpeg), **self._status()})
        if path == "/api/config/export":
            exported = copy.deepcopy(engine.cfg)
            # 备份可能被转发或上传到仓库；AI 密钥属于本机凭据，不随配置导出。
            exported.setdefault("settings", {}).pop("ai_api_key", None)
            return self._send({"format": BACKUP_FORMAT, "version": 1, "app_version": VERSION,
                               "exported_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "config": exported})
        if path == "/api/debug/fps":
            pm = engine.sensors.fps.presentmon
            return self._send({"running": pm.running, "error": pm.error, **pm.debug})
        if path == "/api/status":
            return self._send(self._status())
        if path == "/api/device":
            try:
                return self._send(self._device_info())
            except Exception as e:
                return self._send({"error": str(e)}, code=503)
        if path == "/api/font_preview.png":
            name = qs.get("name", [""])[0]
            if name and name not in renderer.list_fonts():
                return self._send({"error": "字体不支持中文或不存在"}, code=404)
            preview_text = qs.get("text", [""])[0][:80]
            return self._send(renderer.font_preview_png(name, preview_text), "image/png")
        if path == "/api/skins":
            return self._send(themes.catalog())
        if path == "/api/layouts":
            return self._send([{"id": k, "name": v[0], "description": v[1]} for k, v in themes.LAYOUTS.items()])
        if path == "/api/preset_themes":
            return self._send(theme_ops.catalog(engine.cfg))
        if path == "/api/skin_preview.png":  # uma tela do usuário desenhada com a skin pedida
            name = qs.get("name", [""])[0]
            skin = engine.cfg["skins"].get(name) or (themes.pack(name) or {}).get("skin")
            screens = [sc for sc in engine.cfg["screens"] if sc.get("kind") != "device_video"] or [themes.dashboard()]
            screen = screens[min(int(qs.get("screen", ["0"])[0] or 0), len(screens) - 1)]
            if not skin:
                return self._send({"error": "未找到皮肤"}, code=404)
            with engine.preview_lock:
                ctx = engine.context(screen, engine.preview_media)
                ctx.skin = skin
                img = renderer.render(screen, engine.logical_size(), ctx)
            img.thumbnail((400, 400))
            return self._png(img)
        m = re.fullmatch(r"/api/preview/(\d+)\.(png|jpe?g)", path)
        if m:
            index = int(m.group(1))
            # 网页编辑舞台使用独立参考读数（缺值显示示例、无媒体时仍展示歌曲卡片），
            # 不读取实体 last_frame。实体副屏与 /api/live.jpg 仍完全使用真实数据。
            img = engine.render_editor_preview(index)
            return self._png(img) if m.group(2) == "png" else self._jpeg(img)
        if path == "/api/live.png":
            img = engine.last_frame or engine.render_preview(engine.current)
            return self._png(img)
        if path in ("/api/live.jpg", "/api/live.jpeg"):
            img = engine.last_frame or engine.render_preview(engine.current)
            return self._jpeg(img)
        if path.startswith("/media/"):
            name = safe_name(path[7:])
            p = os.path.join(MEDIA_DIR, name or "")
            if name and os.path.isfile(p):
                with open(p, "rb") as f:
                    return self._send(f.read(), mimetypes.guess_type(p)[0] or "application/octet-stream")
        p = os.path.normpath(os.path.join(WEB_DIR, path.lstrip("/")))
        if p.startswith(WEB_DIR) and os.path.isfile(p):
            with open(p, "rb") as f:
                return self._send(f.read(), (mimetypes.guess_type(p)[0] or "text/plain") + "; charset=utf-8")
        self._send({"error": "未找到资源"}, code=404)

    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(url.query)
        try:
            if url.path == "/api/config":
                try:
                    cfg = validate_config_structure(json.loads(self._body()), "网页配置")
                except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as e:
                    return self._send({"error": str(e)}, code=400)
                engine.update_config(cfg)
                want = bool(cfg.get("settings", {}).get("autostart"))
                if not STATE["admin_task"] and want != autostart.is_enabled():
                    autostart.set_enabled(want)
                return self._send({"ok": True, "config": engine.cfg})
            if url.path == "/api/system_alerts/test":
                return self._send(engine.test_system_alert())
            if url.path == "/api/ai/theme/generate":
                try:
                    try:
                        payload = json.loads(self._body() or b"{}")
                    except (ValueError, UnicodeDecodeError) as exc:
                        raise ai_theme.AIThemeError("请求不是有效的 JSON") from exc
                    if not isinstance(payload, dict):
                        raise ai_theme.AIThemeError("请求格式错误，需要 JSON 对象")
                    proposal = ai_theme.request_proposal(payload.get("prompt", ""), engine.cfg)
                    return self._send({"ok": True, "proposal": proposal})
                except (ai_theme.AIThemeError, ValueError, TypeError) as exc:
                    return self._send({"error": str(exc)}, code=400)
            if url.path == "/api/ai/theme/apply":
                try:
                    try:
                        proposal = json.loads(self._body() or b"{}")
                    except (ValueError, UnicodeDecodeError) as exc:
                        raise ai_theme.AIThemeError("请求不是有效的 JSON") from exc
                    result = ai_theme.apply_proposal(engine.cfg, proposal)
                    cfg = result.pop("config")
                    engine.update_config(cfg)
                    if isinstance(result.get("index"), int):
                        engine.goto(result["index"])
                    return self._send({"ok": True, "config": engine.cfg, **result})
                except (ai_theme.AIThemeError, ValueError, TypeError) as exc:
                    return self._send({"error": str(exc)}, code=400)
            if url.path == "/api/config/import":
                body = self._body()
                if len(body) > 25 * 1024 * 1024:
                    return self._send({"error": "备份文件过大（上限 25 MB）"}, code=413)
                try:
                    payload = json.loads(body.decode("utf-8-sig"))
                    current = copy.deepcopy(engine.cfg)
                    cfg = validate_backup_config(payload, current)
                except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as e:
                    return self._send({"error": f"无法导入：{e}"}, code=400)
                backup_dir = os.path.join(DATA_DIR, "backups")
                os.makedirs(backup_dir, exist_ok=True)
                backup_name = time.strftime("config-before-import-%Y%m%d-%H%M%S.json")
                backup_path = os.path.join(backup_dir, backup_name)
                with open(backup_path, "w", encoding="utf8") as f:
                    json.dump(current, f, ensure_ascii=False, indent=2)
                old = sorted(n for n in os.listdir(backup_dir) if n.startswith("config-before-import-") and n.endswith(".json"))
                for name in old[:-20]:
                    try: os.remove(os.path.join(backup_dir, name))
                    except OSError: pass
                engine._wallpaper = ""; engine._wallpaper_error = ""
                engine.update_config(cfg)
                return self._send({"ok": True, "config": engine.cfg, "backup": backup_name,
                                   "summary": {"screens": len(cfg["screens"]), "skins": len(cfg["skins"]), "custom_themes": len(cfg.get("custom_themes", {}))}})
            if url.path == "/api/upload":
                name = safe_name(qs.get("name", [""])[0])
                if not name:
                    return self._send({"error": "不支持的文件类型"}, code=400)
                with open(os.path.join(MEDIA_DIR, name), "wb") as f:
                    f.write(self._body())
                return self._send({"ok": True, "name": name, "media": media_list()})
            if url.path == "/api/media/delete":
                name = safe_name(qs.get("name", [""])[0])
                if name and os.path.isfile(os.path.join(MEDIA_DIR, name)):
                    os.remove(os.path.join(MEDIA_DIR, name))
                return self._send({"ok": True, "media": media_list()})
            if url.path == "/api/device/delete":
                name = os.path.basename(qs.get("name", [""])[0])
                if not name.lower().endswith(".mp4"):
                    return self._send({"error": "文件名无效"}, code=400)
                engine.device_call(lambda lcd: lcd.delete_video(name), timeout=30)
                engine._video = None  # se era o vídeo tocando, a tela de vídeo envia de novo na próxima vez
                return self._send(self._device_info())
            if url.path == "/api/debug/trace":  # liga/desliga o registro do tráfego USB
                import turzx_screen
                turzx_screen.TRACE["on"] = qs.get("on", ["1"])[0] == "1"
                return self._send({"ok": True, "on": turzx_screen.TRACE["on"], "path": turzx_screen.TRACE_PATH})
            if url.path == "/api/debug/blank":  # testa o apagar/reacender usado no desligamento e na suspensão
                if qs.get("on", ["1"])[0] == "1":
                    engine.blank()
                else:
                    engine.wake()
                return self._send({"ok": True})
            if url.path == "/api/quit":  # usado para atualizar o programa (o servidor só aceita conexões locais)
                threading.Timer(0.5, QUIT_APP).start()
                return self._send({"ok": True})
            if url.path == "/api/admin_mode":
                if STATE["admin_pending"]:
                    return self._send({"error": "已有一个权限请求正在等待处理"}, code=409)
                on = qs.get("on", ["1"])[0] == "1"
                STATE.update(admin_pending=True, admin_error="")
                threading.Thread(target=admin_mode_worker, args=(on,), daemon=True).start()
                return self._send({"ok": True, "pending": True})
            if url.path == "/api/boot_screen":
                on = qs.get("on", ["1"])[0] == "1"
                if STATE["admin"]:  # já elevado: sem pedir permissão de novo
                    code = autostart.install_boot_task(DATA_DIR) if on else autostart.remove_boot_task()
                else:
                    code = autostart.run_elevated("--install-boot-task" if on else "--remove-boot-task")
                if code is None:
                    return self._send({"error": "管理员权限未授予"}, code=403)
                if code != 0:
                    return self._send({"error": f"Windows 拒绝了请求（错误码 {code}）"}, code=500)
                STATE["boot_task"] = on
                engine.cfg["settings"]["boot_screen_enabled"] = on
                save_config(engine.cfg)
                return self._send({"ok": True})
            if url.path == "/api/skin/use":
                name = qs.get("name", [""])[0]
                cfg = json.loads(json.dumps(engine.cfg))
                if name not in cfg["skins"] and themes.pack(name):
                    cfg["skins"][name] = themes.pack(name)["skin"]
                if name not in cfg["skins"]:
                    return self._send({"error": "未找到皮肤"}, code=404)
                cfg["settings"]["skin"] = name
                mapped_theme = next(
                    (k for k, v in themes.PRESET_THEMES.items() if v["skin"] == name),
                    next((k for k, v in cfg.get("custom_themes", {}).items() if v.get("skin") == name), None))
                # 普通配色皮肤只改全局配色；没有映射到主题时保留当前主题，避免突然显示所有主题的屏幕。
                if mapped_theme:
                    cfg["settings"]["active_theme_id"] = mapped_theme
                else:
                    # 内置主题屏幕都保存了显式 skin；若不更新这些引用，普通/自建皮肤
                    # 只写 settings.skin 会被 screen.skin 覆盖，界面看起来毫无作用。
                    active = cfg.get("settings", {}).get("active_theme_id")
                    for screen in cfg.get("screens", []):
                        if screen.get("theme_id") == active and screen.get("enabled", True):
                            screen["skin"] = name
                engine.update_config(cfg)
                return self._send({"ok": True, "config": engine.cfg})
            if url.path in ("/api/theme/apply", "/api/theme/custom/save", "/api/theme/custom/rename",
                            "/api/theme/custom/copy_screen", "/api/theme/custom/delete", "/api/theme/reset"):
                try:
                    if url.path == "/api/theme/apply":
                        result = theme_ops.apply(engine.cfg, qs.get("id", [""])[0])
                    elif url.path == "/api/theme/reset":
                        result = theme_ops.reset_builtin(engine.cfg, qs.get("id", [""])[0])
                    elif url.path == "/api/theme/custom/delete":
                        result = theme_ops.delete_custom(engine.cfg, qs.get("id", [""])[0])
                    else:
                        payload = json.loads(self._body() or b"{}")
                        if url.path == "/api/theme/custom/save":
                            result = theme_ops.create_custom(engine.cfg, payload.get("name", ""))
                        elif url.path == "/api/theme/custom/rename":
                            result = theme_ops.rename_custom(engine.cfg, payload.get("id", ""), payload.get("name", ""))
                        else:
                            result = theme_ops.copy_screens(engine.cfg, payload.get("id", ""), payload.get("screens", []))
                    cfg = result.pop("config")
                    engine.update_config(cfg)
                    if isinstance(result.get("index"), int):
                        engine.goto(result["index"])
                    return self._send({"ok": True, "config": engine.cfg, **result})
                except theme_ops.ThemeError as e:
                    return self._send({"error": str(e)}, code=e.status)
            if url.path == "/api/layout/add":
                lay = themes.LAYOUTS.get(qs.get("id", [""])[0])
                if not lay:
                    return self._send({"error": "未找到预设屏幕"}, code=404)
                cfg = json.loads(json.dumps(engine.cfg))
                cfg["screens"].append(lay[2]())
                engine.update_config(cfg)
                return self._send({"ok": True, "config": engine.cfg, "index": len(cfg["screens"]) - 1})
            if url.path == "/api/wallpaper/play":
                name = os.path.basename(qs.get("name", [""])[0])
                files = engine.device_call(lambda lcd: lcd.list_videos(), timeout=15)
                if name not in files or not name.lower().endswith(".mp4"):
                    return self._send({"error": "存储卡中未找到该视频"}, code=404)
                engine._wallpaper_error = ""; engine._wallpaper = name
                return self._send({"ok": True, "wallpaper": name})
            if url.path == "/api/wallpaper/stop":
                engine._wallpaper = ""; engine._wallpaper_error = ""
                return self._send({"ok": True})
            if url.path == "/api/wallpaper/install":
                name = qs.get("name", [""])[0]
                return self._send(engine.install_wallpaper(name))
            if url.path == "/api/control":
                cmd = json.loads(self._body())
                act = cmd.get("action")
                if act == "next":
                    engine.pinned = None
                    engine.step(1)
                elif act == "prev":
                    engine.pinned = None
                    engine.step(-1)
                elif act == "pin":
                    engine.pinned = int(cmd["index"])
                    engine.goto(engine.pinned)
                elif act == "unpin":
                    engine.pinned = None
                    engine.screen_started = time.time()
                return self._send(self._status())
        except Exception as e:
            return self._send({"error": str(e)}, code=500)
        self._send({"error": "未找到资源"}, code=404)


def admin_mode_worker(on):
    """Pede a permissão do Windows (UAC) sem travar o editor, que acompanha pelo /api/status."""
    try:
        code = autostart.run_elevated("--install-admin-task" if on else "--remove-admin-task")
        if code is None:
            STATE["admin_error"] = "Windows 未授予管理员权限。"
        elif code != 0:
            STATE["admin_error"] = f"无法{'创建' if on else '移除'}计划任务（错误码 {code}）。"
        else:
            STATE["admin_task"] = on
            if on:
                RESTART_ELEVATED()
                return
            if engine.cfg["settings"].get("autostart"):
                autostart.set_enabled(True)
    finally:
        STATE["admin_pending"] = False


AFTERBURNER_MSG = (
    "为了显示 CPU 温度、完整 GPU 数据和游戏 FPS，TURZX 屏境会使用 "
    "MSI Afterburner 和 RivaTuner Statistics Server，但检测到它们没有运行。\n\n"
    "1. 请从微星官网下载 MSI Afterburner：\n   https://www.msi.com/Landing/afterburner/graphics-cards\n"
    "2. 安装时请保留 RivaTuner Statistics Server 的勾选。\n"
    "3. 请保持这两个程序运行，并设置为随 Windows 启动。\n\n"
    "其余功能（时钟、天气、CPU/GPU/RAM 占用率、硬盘、GIF）无需它们也能使用。"
    "本提示只显示一次；各数据源状态可在“设置 → 数据源”中查看。")


def warn_missing_afterburner():
    """Aviso de primeiro uso (equivale ao aviso de instalação)."""
    time.sleep(8)
    st = engine.cfg["settings"]
    if engine.sensors.snapshot().get("afterburner") or st.get("afterburner_warned"):
        return
    st["afterburner_warned"] = True
    save_config(engine.cfg)
    ctypes.windll.user32.MessageBoxW(0, AFTERBURNER_MSG, "TURZX 屏境：建议安装 MSI Afterburner", 0x40 | 0x10000)


def already_running(url):
    try:
        urllib.request.urlopen(url + "api/status", timeout=1.5)
        return True
    except Exception:
        return False


def main():
    global engine, RESTART_ELEVATED, QUIT_APP
    args = set(sys.argv[1:])
    if "--install-admin-task" in args:  # chamado já elevado pelo próprio app
        sys.exit(autostart.install_task())
    if "--remove-admin-task" in args:
        sys.exit(autostart.remove_task())
    if "--install-boot-task" in args:
        sys.exit(autostart.install_boot_task(DATA_DIR))
    if "--remove-boot-task" in args:
        sys.exit(autostart.remove_boot_task())
    if "--boot-screen" in args:  # antes do login (tarefa como SYSTEM): só a tela de inicialização
        import bootscreen
        bootscreen.run(local="--local-boot" in args)
        return
    ensure_data_dir()
    autostart.migrate_legacy(DATA_DIR)
    if getattr(sys, "frozen", False):  # sem console: mensagens vão para o log
        sys.stdout = sys.stderr = open(LOG_PATH, "a", encoding="utf8", buffering=1)
    url = f"http://{HOST}:{PORT}/"
    if already_running(url):  # segunda execução: só abre o editor da que já está rodando
        if "--background" not in args:
            open_editor(url, use_system_browser="--system-browser" in args)
        return
    STATE["admin_task"] = autostart.task_installed()
    if STATE["admin_task"] and not STATE["admin"]:
        # modo administrador ativo, mas aberto pelo atalho comum: reabre pela tarefa (elevado, sem UAC)
        if autostart.run_task() == 0:
            if "--background" not in args:
                threading.Timer(6.0, open_editor, [url, "--system-browser" in args]).start()
                time.sleep(7)
            return
    if STATE["admin_task"] and STATE["admin"] and autostart.task_outdated():
        autostart.install_task()  # versão anterior tinha atraso de 10 s no login
    local_boot = None
    try:
        with open(CONFIG_PATH, encoding="utf8") as f:
            if json.load(f).get("settings", {}).get("boot_screen_enabled"):
                local_boot = subprocess.Popen(
                    [sys.executable, "--boot-screen", "--local-boot", "--data", DATA_DIR],
                    creationflags=0x08000000)
    except (OSError, ValueError, TypeError):
        local_boot = None
    STATE["boot_task"] = autostart.boot_task_installed()
    engine = Engine()
    engine.cfg["settings"]["autostart"] = STATE["admin_task"] or autostart.is_enabled()
    if engine.cfg["settings"].get("boot_screen_enabled"):
        STATE["boot_task"] = True
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()  # avisa a tela de inicialização
    if local_boot is not None:
        try:
            local_boot.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            local_boot.terminate()
    engine.start()  # conecta à tela o quanto antes; o resto da abertura segue em paralelo
    import power
    # 关机/睡眠以及仅关闭电脑显示器时同步熄灭副屏；恢复显示时重新点亮并重绘。
    power.watch(on_off=engine.blank, on_resume=engine.wake,
                on_monitor_off=engine.blank, on_monitor_on=engine.wake)
    threading.Thread(target=warn_missing_afterburner, daemon=True).start()
    print(f"{time.ctime()} TURZX 屏境正在运行：{url}")
    if not args & {"--background", "--no-browser"}:
        threading.Timer(1.0, open_editor, [url, "--system-browser" in args]).start()

    def quit_app():
        engine.blank()  # não deixa a tela congelada no último quadro
        engine.stop()
        engine.sensors.fps.presentmon.stop()
        server.shutdown()
        server.server_close()

    def restart_elevated():
        """Fecha esta instância (porta serial e servidor) e abre a versão elevada pela tarefa agendada."""
        quit_app()
        engine.thread.join(10)
        autostart.run_task()
        import tray
        tray.stop()

    RESTART_ELEVATED = restart_elevated

    def quit_all():
        quit_app()
        import tray
        tray.stop()

    QUIT_APP = quit_all

    try:
        if "--no-tray" in args:
            while True:
                time.sleep(3600)
        else:
            import tray
            tray.run(engine, url, quit_app)
    except KeyboardInterrupt:
        quit_app()


if __name__ == "__main__":
    main()
