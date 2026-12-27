"""统一系统警报中心：阈值监控、迟滞、冷却与主题化覆盖屏。"""
import copy
import math

DEFAULT_COOLDOWN_MINUTES = 30.0
NETWORK_GRACE_SECONDS = 5.0


def _num(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _setting(settings, key, default, low, high):
    try:
        return max(low, min(high, float(settings.get(key, default))))
    except (TypeError, ValueError):
        return float(default)


def design_temperature_limits(values):
    cpu_text = (str(values.get("cpu_name") or "") + " " + str(values.get("cpu_name_full") or "") + " " + str(values.get("cpu_vendor") or "")).lower()
    gpu_text = (str(values.get("gpu_name") or "") + " " + str(values.get("gpu_name_full") or "") + " " + str(values.get("gpu_vendor") or "")).lower()
    if "ryzen" in cpu_text or "amd" in cpu_text:
        cpu = 95.0
    elif "ultra" in cpu_text:
        cpu = 105.0
    elif "intel" in cpu_text:
        cpu = 100.0
    else:
        cpu = 100.0
    if "nvidia" in gpu_text or "geforce" in gpu_text or "rtx" in gpu_text or "gtx" in gpu_text:
        gpu = 95.0
    elif "amd" in gpu_text or "radeon" in gpu_text:
        gpu = 110.0
    elif "intel" in gpu_text or "arc" in gpu_text:
        gpu = 100.0
    else:
        gpu = 100.0
    return cpu, gpu


class SystemAlarmCenter:
    def __init__(self):
        self._states = {}
        self._network_bad_since = None
        self.limits = {"cpu_temp": 100.0, "gpu_temp": 100.0}

    def reset(self):
        self._states.clear()
        self._network_bad_since = None

    def evaluate(self, values, settings, now, battery=None):
        if not settings.get("system_alerts_enabled", True):
            self.reset()
            return [], []
        design_cpu, design_gpu = design_temperature_limits(values)
        configured_cpu = _num(settings.get("alert_cpu_temp"))
        configured_gpu = _num(settings.get("alert_gpu_temp"))
        cpu_limit = _setting(settings, "alert_cpu_temp", design_cpu, 50, 115) if configured_cpu and configured_cpu > 0 else design_cpu
        gpu_limit = _setting(settings, "alert_gpu_temp", design_gpu, 45, 115) if configured_gpu and configured_gpu > 0 else design_gpu
        self.limits = {"cpu_temp": round(cpu_limit, 1), "gpu_temp": round(gpu_limit, 1)}
        ram_limit = _setting(settings, "alert_memory_percent", 90, 50, 99)
        vram_limit = _setting(settings, "alert_vram_percent", 90, 50, 99)
        disk_free_limit = _setting(settings, "alert_disk_free_percent", 10, 1, 50)
        battery_limit = _setting(settings, "alert_battery_percent", 20, 5, 50)
        network_enabled = settings.get("alert_network_disconnect", True) is not False
        cooldown = _setting(settings, "alert_cooldown_minutes", DEFAULT_COOLDOWN_MINUTES, 1, 180) * 60.0
        raw = {}

        cpu = _num(values.get("cpu_temp"))
        if cpu is not None and 0 < cpu < 150:
            raw["cpu_temp"] = ("critical" if cpu >= cpu_limit + 8 else "warning", "处理器温度过高",
                               f"{cpu:.0f}℃", f"CPU 已达到 {cpu:.0f}℃，阈值 {cpu_limit:.0f}℃。请检查散热并避免继续高负载运行。",
                               cpu >= cpu_limit, cpu <= cpu_limit - 3)
        gpu = _num(values.get("gpu_temp"))
        if gpu is not None and 0 < gpu < 140:
            raw["gpu_temp"] = ("critical" if gpu >= gpu_limit + 8 else "warning", "显卡温度过高",
                               f"{gpu:.0f}℃", f"GPU 已达到 {gpu:.0f}℃，阈值 {gpu_limit:.0f}℃。请检查风扇、风道与显卡功耗。",
                               gpu >= gpu_limit, gpu <= gpu_limit - 3)
        ram = _num(values.get("ram_percent"))
        if ram is not None and ram > 0:
            raw["ram"] = ("critical" if ram >= 97 else "warning", "内存空间不足",
                          f"{ram:.0f}%", f"物理内存占用 {ram:.0f}%，已超过阈值 {ram_limit:.0f}%。请关闭占用较高的程序。",
                          ram >= ram_limit, ram <= ram_limit - 3)
        vram = _num(values.get("gpu_mem_percent"))
        if vram is not None and vram > 0:
            raw["vram"] = ("critical" if vram >= 97 else "warning", "显存空间不足",
                           f"{vram:.0f}%", f"显存占用 {vram:.0f}%，已超过阈值 {vram_limit:.0f}%。请降低纹理或分辨率设置。",
                           vram >= vram_limit, vram <= vram_limit - 3)
        for key, value in values.items():
            if not (key.startswith("disk_") and key.endswith("_percent")):
                continue
            letter = key[5:-8]
            if len(letter) != 1 or key == "disk_percent":
                continue
            used = _num(value)
            if used is None or used <= 0:
                continue
            free = 100.0 - used
            label = str(values.get(f"disk_{letter}_label") or f"{letter.upper()} 盘")
            raw[f"disk_{letter}"] = ("critical" if free < disk_free_limit / 2 else "warning", "磁盘剩余空间不足",
                                     f"{free:.1f}%", f"{label} 仅剩约 {free:.1f}% 空间，低于阈值 {disk_free_limit:.0f}%。请及时清理或转移文件。",
                                     free <= disk_free_limit, free >= disk_free_limit + 2)
        if battery is not None:
            percent = _num(getattr(battery, "percent", None))
            plugged = bool(getattr(battery, "power_plugged", False))
            if percent is not None:
                raw["battery"] = ("critical" if percent <= battery_limit / 2 else "warning", "电池电量不足",
                                  f"{percent:.0f}%", f"电池剩余 {percent:.0f}%，阈值 {battery_limit:.0f}%。请连接电源适配器。",
                                  percent <= battery_limit and not plugged, percent > battery_limit + 3 or plugged)

        ping = _num(values.get("ping_ms"))
        loss = _num(values.get("ping_loss"))
        bad_network = network_enabled and ping is None and loss is not None and loss >= 95
        if bad_network:
            if self._network_bad_since is None:
                self._network_bad_since = now
            sustained = now - self._network_bad_since >= NETWORK_GRACE_SECONDS
            raw["network"] = ("warning", "网络连接中断", "OFFLINE", "连续网络探测失败，当前网络可能已断开。请检查网线、Wi‑Fi 或路由器。",
                              sustained, False)
        else:
            self._network_bad_since = None
            raw["network"] = ("", "", "", "", False, True)

        order = ("cpu_temp", "gpu_temp", "ram", "vram", "disk", "battery", "network")
        new_alerts = []
        active = []
        for key, item in raw.items():
            severity, title, value, detail, bad, recovered = item
            state = self._states.setdefault(key, {"active": False, "last_trigger": -1e12})
            if bad:
                state["active"] = True
                alert = {"id": key, "severity": severity, "title": title, "value": value, "detail": detail}
                active.append(alert)
                if now - state["last_trigger"] >= cooldown:
                    state["last_trigger"] = now
                    new_alerts.append(alert)
            elif recovered:
                state["active"] = False
        active.sort(key=lambda a: (0 if a["severity"] == "critical" else 1,
                                   next((i for i, name in enumerate(order) if a["id"].startswith(name)), 99)))
        return new_alerts, active


def build_warning(alerts, theme_name, skin_name, skin, background, bg_decor=None, portrait=False):
    """当前主题背景和字体上的高对比警告版式。"""
    alerts = list(alerts or [])
    primary = alerts[0] if alerts else {"severity": "warning", "title": "系统状态提醒", "value": "!", "detail": "请检查设备状态。"}
    skin = skin or {}
    warn, accent, muted = skin.get("warn", "#FF453A"), skin.get("accent", "#64D2FF"), skin.get("muted", "#AAB4C3")
    dark, text = "#180609F2", "#FFF8F2"
    extra = f"另有 {len(alerts) - 1} 项异常同时存在" if len(alerts) > 1 else "统一系统警报中心"
    if portrait:
        widgets = [
            {"type": "panel", "x": 18, "y": 24, "w": 444, "h": 752, "radius": 26, "fill": dark, "outline": warn, "outline_width": 4},
            {"type": "vector", "style": "radar", "x": 170, "y": 76, "w": 140, "h": 140, "color": warn, "color2": accent, "speed": 1.35},
            {"type": "text", "text": theme_name + " · 系统警报", "x": 40, "y": 242, "w": 400, "h": 34, "size": 20, "color": accent, "font": "$font_num", "align": "center"},
            {"type": "text", "text": primary["title"], "x": 38, "y": 296, "w": 404, "h": 70, "size": 40, "color": text, "font": "$font_title", "align": "center", "fit": True},
            {"type": "text", "text": primary["value"], "x": 34, "y": 380, "w": 412, "h": 124, "size": 104, "color": warn, "font": "$font_title", "align": "center", "fit": True},
            {"type": "panel", "x": 70, "y": 522, "w": 340, "h": 3, "radius": 1, "fill": warn, "outline": warn, "outline_width": 0},
            {"type": "text", "text": primary["detail"], "x": 48, "y": 550, "w": 384, "h": 118, "size": 23, "color": text, "font": "$font_num", "align": "center", "fit": True},
            {"type": "text", "text": extra, "x": 48, "y": 684, "w": 384, "h": 28, "size": 17, "color": accent, "font": "$font_num", "align": "center"},
            {"type": "text", "text": "请及时处理 · 不替代硬件保护机制", "x": 48, "y": 722, "w": 384, "h": 26, "size": 14, "color": muted, "font": "$font_num", "align": "center"},
        ]
    else:
        widgets = [
            {"type": "panel", "x": 20, "y": 24, "w": 760, "h": 432, "radius": 28, "fill": dark, "outline": warn, "outline_width": 4},
            {"type": "vector", "style": "radar", "x": 632, "y": 66, "w": 110, "h": 110, "color": warn, "color2": accent, "speed": 1.35},
            {"type": "text", "text": theme_name + " · 系统警报", "x": 60, "y": 48, "w": 540, "h": 32, "size": 20, "color": accent, "font": "$font_num", "align": "left"},
            {"type": "text", "text": primary["title"], "x": 60, "y": 102, "w": 520, "h": 66, "size": 44, "color": text, "font": "$font_title", "align": "left", "fit": True},
            {"type": "text", "text": primary["value"], "x": 56, "y": 170, "w": 360, "h": 118, "size": 94, "color": warn, "font": "$font_title", "align": "left", "fit": True},
            {"type": "panel", "x": 60, "y": 300, "w": 680, "h": 3, "radius": 1, "fill": warn, "outline": warn, "outline_width": 0},
            {"type": "text", "text": primary["detail"], "x": 60, "y": 322, "w": 680, "h": 66, "size": 24, "color": text, "font": "$font_num", "align": "left", "fit": True},
            {"type": "text", "text": extra, "x": 60, "y": 402, "w": 480, "h": 28, "size": 17, "color": accent, "font": "$font_num", "align": "left"},
            {"type": "text", "text": "请及时处理", "x": 560, "y": 402, "w": 180, "h": 28, "size": 16, "color": muted, "font": "$font_num", "align": "right"},
        ]
    return {"name": "系统警报", "theme_role": "system_alert", "skin": skin_name,
            "background": copy.deepcopy(background), "bg_decor": copy.deepcopy(bg_decor or []), "widgets": widgets}
