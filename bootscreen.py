"""Tela de inicialização: roda antes do login (tarefa do Windows "ao iniciar o sistema", como SYSTEM).

Acende a tela com a skin do usuário, relógio, data e uso de CPU/RAM enquanto o Windows inicia.
Quando o TURZX Studio normal abre (depois do login), libera a tela e fecha: o app normal assume
sem a tela apagar no meio.
"""
import json
import time
import urllib.request
from datetime import datetime

import psutil
import renderer
from engine import ROTATIONS, dirty_rects
from media import MediaCache
from paths import CONFIG_PATH, LOG_PATH, MEDIA_DIR
from sensors import DAYS, MONTHS
from turzx_screen import TurzxScreen

APP_URL = "http://127.0.0.1:8777/api/status"
MAX_HOURS = 12  # se ninguém fizer login, não fica rodando para sempre
DEVICE_WAIT_SECONDS = 15 * 60
LOCAL_MIN_SECONDS = 2.5


def _log(msg):
    try:
        with open(LOG_PATH, "a", encoding="utf8") as f:
            f.write(f"{time.ctime()} 开机画面：{msg}\n")
    except OSError:
        pass


def _app_running():
    try:
        urllib.request.urlopen(APP_URL, timeout=0.5)
        return True
    except Exception:
        return False


def layout(local=False):
    T = lambda text, y, h, size, color, font: {"type": "text", "text": text, "x": 0, "y": y, "w": 800, "h": h,
                                                 "size": size, "color": color, "font": font, "align": "center"}
    return {"background": {"type": "gradient", "color1": "$bg1", "color2": "$bg2", "direction": "diagonal"},
            "widgets": [
                T("{time}", 70, 150, 150, "$text", "$font_title"),
                T("{month}{day}日 {weekday}", 220, 40, 30, "$muted", "$font"),
                T("正在启动 TURZX 屏境…" if local else "正在启动 Windows…", 290, 34, 22, "$accent", "$font"),
                {"type": "bar", "value": "boot_progress", "x": 200, "y": 350, "w": 400, "h": 8,
                 "color": "$accent", "bg": "#ffffff22", "min": 0, "max": 100, "radius": 4},
                T("启动 {boot_progress:.0f}% · 已用时 {boot_elapsed:.0f} 秒   ·   CPU {cpu_percent:.0f}%   ·   RAM {ram_percent:.0f}%",
                  364, 30, 18, "$muted", "$font"),
                T("TURZX 屏境 · 作者 Niku", 438, 30, 16, "$muted", "$font"),
            ]}


def run(local=False):
    if not local and _app_running():
        return
    _log("本地软件启动画面任务已启动" if local else "Windows 开机画面任务已启动")
    task_started = time.monotonic()
    try:
        with open(CONFIG_PATH, encoding="utf8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        cfg = {"settings": {}, "skins": {}}
    st = cfg.get("settings", {})
    skin = cfg.get("skins", {}).get(st.get("skin")) or {"bg1": "#0e1430", "bg2": "#3a1250", "accent": "#00dcff",
                                                          "text": "#f0f2ff", "muted": "#9aa3cc"}
    size, rot = ROTATIONS.get(st.get("orientation"), ROTATIONS["landscape"])
    screen = layout(local)
    media = MediaCache(MEDIA_DIR)
    psutil.cpu_percent()

    lcd, deadline = None, time.time() + DEVICE_WAIT_SECONDS
    while lcd is None:  # no início do boot a porta USB pode ainda não existir
        if ((not local and _app_running()) or time.time() > deadline):
            return
        try:
            lcd = TurzxScreen(st.get("port") or None)
            lcd.hello()
        except Exception:
            lcd = None
            time.sleep(1)
    _log("已连接，正在显示开机画面")
    old = None
    end = time.time() + MAX_HOURS * 3600
    shown_at = None
    try:
        lcd.stop_media()
        while time.time() < end:
            app_ready = _app_running()
            completing = app_ready and (not local or (shown_at is not None and time.time() - shown_at >= LOCAL_MIN_SECONDS))
            now = datetime.now()
            elapsed = max(0.0, time.monotonic() - task_started)
            # 启动阶段随时间推进到 95%；主程序真正就绪后再填满到 100%。
            boot_progress = 100.0 if completing else min(95.0, 5.0 + elapsed / 75.0 * 90.0)
            values = {"time": now.strftime("%H:%M"), "weekday": DAYS[now.weekday()], "day": now.day,
                      "month": MONTHS[now.month - 1], "cpu_percent": psutil.cpu_percent(),
                      "ram_percent": psutil.virtual_memory().percent,
                      "boot_progress": boot_progress, "boot_elapsed": elapsed}
            frame = renderer.render(screen, size, renderer.Context(values, {}, [], skin, media))
            native = frame.rotate(rot, expand=True) if rot else frame
            if old is None:
                lcd.show_full(native)
                lcd.set_brightness(int(st.get("brightness", 60)))  # acende já com a imagem
                shown_at = time.time()
            else:
                for x, y, w, h in dirty_rects(old, native):
                    lcd.show_region(native.crop((x, y, x + w, y + h)), x, y)
            old = native
            if completing:
                _log("启动完成，进度条已填满")
                time.sleep(.45)
                break
            time.sleep(.25)
        _log("主程序已打开，正在移交副屏")
    except Exception as e:
        _log(f"错误：{e}")
    finally:
        lcd.close()
