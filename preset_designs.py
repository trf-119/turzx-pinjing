"""预设主题的独立布局套件：同一主题使用一致的构图语言，而不只是换配色。"""
import copy
from functools import lru_cache

import instrument_design
import music_designs
from screen_bg import apply_screen_background
from themes import BG, LAYOUTS, NUM, PRESET_THEMES, TITLE, P, T

ROLE_BY_PRESET = {
    "brief": "status", "theme_minimal_status": "status", "theme_geek_host": "status",
    "music_stage": "music", "theme_minimal_media": "music", "theme_geek_audio": "music", "music_full": "music",
    "game": "game", "theme_geek_game": "game",
    "minimal_clock": "clock", "theme_minimal_time": "clock",
    "weather_life": "weather", "network": "network", "theme_geek_net": "network",
    "hardware": "hardware",
    "theme_hacker_main": "status", "theme_hacker_trace": "network", "theme_ink_main": "status", "theme_ink_weather": "weather",
    "theme_tron_main": "status", "theme_persona_main": "status", "theme_lab_main": "status", "theme_nothing_main": "status",
    "theme_mac_main": "status", "theme_tactical_main": "status",
    "theme_gundam_armor": "status", "theme_gundam_battle": "game", "theme_gundam_maintenance": "hardware",
    "theme_eve_bridge": "status", "theme_eve_warp": "game", "theme_eve_echo": "music",
    "theme_forest_day": "status", "theme_forest_vitals": "hardware", "theme_forest_music": "music",
    "theme_sunset_evening": "clock", "theme_sunset_game": "game", "theme_sunset_weather": "weather",
    "theme_sunset_music": "music", "theme_gundam_music": "music",
    "theme_neon_pulse": "status", "theme_neon_game": "game",
    "theme_bocchi_stage": "status", "theme_bocchi_gear": "hardware", "theme_bocchi_live": "music",
    "theme_eva_bio": "status", "theme_eva_sync": "game",
}


def role_of(screen):
    return screen.get("theme_role") or ROLE_BY_PRESET.get(screen.get("preset_id"))


def _bare_name(name):
    """屏幕列表只显示功能名，不重复携带当前主题前缀（如“摇滚 · 音乐现场”→“音乐现场”）。"""
    return str(name or "").split(" · ", 1)[-1].strip()


def _mark(screen, theme, design_id):
    screen["name"] = _bare_name(screen.get("name"))
    screen["theme_id"] = theme
    screen["preset_id"] = "theme_" + design_id
    screen["preset_version"] = 2  # 2.5.0：现有屏幕嵌入更多真实历史走势图
    screen["skin"] = PRESET_THEMES[theme]["skin"]
    screen["theme_role"] = ROLE_BY_PRESET.get(screen["preset_id"])
    role = screen.get("theme_role")
    if not role:
        text = design_id + " " + screen.get("name", "")
        role = next((r for k, r in (("music", "music"), ("game", "game"), ("weather", "weather"), ("network", "network"), ("hardware", "hardware"), ("clock", "clock")) if k in text), "status")
    if role == "music":
        screen.setdefault("auto_on_music", True)
    return apply_screen_background(screen, theme, role, design_id)


def _line(x, y, w, color="#ffffff24", h=1):
    return {"type": "panel", "x": x, "y": y, "w": w, "h": h, "fill": color, "radius": 0}


def _glass(x, y, w, h, theme="geek", accent="$accent", **extra):
    if theme == "geek":
        out = {"type": "panel", "x": x, "y": y, "w": w, "h": h, "fill": "#03100BC4",
               "outline": accent, "outline_width": 1, "radius": 3}
        out.update(extra)
        return out
    return P(x, y, w, h)


# ------------------------------------------------------------------ 苹果主题
def _apple():
    out = []
    for key in ("brief", "music_stage", "game"):
        screen = LAYOUTS[key][2]()
        screen["theme_id"] = "apple"
        screen["skin"] = PRESET_THEMES["apple"]["skin"]
        screen["theme_role"] = ROLE_BY_PRESET.get(screen.get("preset_id"))
        apply_screen_background(screen, "apple", screen["theme_role"] or "status", screen.get("preset_id", key))
        if key == "music_stage":
            music_designs.apply(screen, "apple")
        out.append(screen)
    return out


# ------------------------------------------------------------------ 简约主题
def _minimal_time():
    w = [
        T("{time}", 46, 62, 530, 190, 174, "$text", TITLE),
        {"type": "weather_icon", "x": 590, "y": 46, "w": 70, "h": 66, "color": "$muted", "color2": "$accent2"},
        T("{weather_temp}°", 668, 50, 88, 54, 36, "$accent2", NUM, "right"),
        T("{weather_city}  ·  {weather_desc}", 520, 118, 236, 30, 18, "$muted", align="right"),
        _line(48, 274, 704),
        T("{date}   {weekday}", 48, 298, 520, 42, 28, "$accent"),
        T("已运行  {uptime}", 48, 390, 420, 30, 19, "$muted"),
        T("{hostname}   ·   {ping_ms} ms", 454, 390, 298, 30, 17, "$muted", align="right"),
    ]
    return _mark({"name": "简约 · 时间", "duration": 20, "enabled": True, "background": dict(BG), "widgets": w}, "minimal", "minimal_time")


def _minimal_status():
    w = [
        T("系统状态", 48, 34, 360, 42, 30, "$text", TITLE),
        T("{time}", 592, 34, 160, 40, 28, "$accent", NUM, "right"),
        T("{date}  {weekday}", 48, 84, 420, 26, 16, "$muted"),
        _line(48, 124, 704),
    ]
    cells = [("处理器占用", "{cpu_percent:.0f}%", "$accent", "cpu_percent"), ("显卡占用", "{gpu_percent:.0f}%", "$accent2", "gpu_percent"),
             ("内存占用", "{ram_percent:.0f}%", "$text", "ram_percent"), ("处理器温度", "{cpu_temp}℃", "$text", "cpu_temp"),
             ("显卡温度", "{gpu_temp:.0f}℃", "$accent2", "gpu_temp"), ("下载速度", "{net_down:.2f} MB/s", "$accent", "net_down")]
    for i, (label, value, col, trend) in enumerate(cells):
        x, y = 48 + (i % 3) * 240, 148 + (i // 3) * 142
        w += [T(label, x, y, 210, 26, 17, "$muted"), T(value, x, y + 34, 222, 64, 46, col, NUM),
              {"type": "graph", "value": trend, "x": x, "y": y + 104, "w": 210, "h": 25, "color": col,
               "min": 0, "max": 100 if trend in ("cpu_percent", "gpu_percent", "ram_percent") else "auto", "thickness": 2, "fill": True}]
        if i % 3 < 2:
            w.append(_line(x + 218, y + 6, 1, "#ffffff18", 82))
    w += [_line(48, 430, 704), T("已运行  {uptime}", 48, 442, 420, 24, 15, "$muted")]
    return _mark({"name": "简约 · 状态", "duration": 15, "enabled": True, "background": dict(BG), "widgets": w}, "minimal", "minimal_status")


def _theme_player(theme, name, preset_id, design_id):
    """复用 Apple Music 式正在播放结构，但字体、颜色、圆角与动态背景沿用本主题皮肤。"""
    screen = LAYOUTS["music_stage"][2]()
    screen.update(name=_bare_name(name), duration=20, enabled=True, theme_id=theme, preset_id=preset_id, preset_version=13,
                  skin=PRESET_THEMES[theme]["skin"], theme_role="music")
    apply_screen_background(screen, theme, "music", design_id)
    return music_designs.apply(screen, theme)


def _minimal_media():
    return _theme_player("minimal", "简约 · 音乐", "theme_minimal_media", "minimal_media")


# ------------------------------------------------------------------ 极客主题
def _geek_host():
    w = [
        T("// SYSTEM TELEMETRY", 26, 10, 430, 34, 22, "$accent", NUM),
        T("{time}", 642, 8, 132, 38, 32, "$accent2", NUM, "right"),
        _glass(16, 54, 376, 280), T("[ CPU // LIVE ]", 28, 64, 160, 26, 17, "$accent", NUM),
        {"type": "brand", "device": "cpu", "x": 194, "y": 62, "w": 184, "h": 28, "color": "$text"},
        {"type": "gauge", "value": "cpu_percent", "x": 24, "y": 102, "w": 150, "h": 150, "color": "$accent", "bg": "#00FF9C1A", "label": "LOAD", "warn_at": 90, "font": NUM},
        T("{cpu_temp}℃", 184, 104, 192, 62, 48, "$text", NUM), T("PWR  {cpu_power} W", 184, 170, 190, 30, 22, "$accent", NUM),
        T("{cpu_freq} MHz  ·  {cpu_cores}", 184, 208, 200, 26, 16, "$muted"),
        {"type": "graph", "value": "cpu_temp", "x": 184, "y": 240, "w": 194, "h": 46, "color": "$accent", "min": 25, "max": 100, "thickness": 2, "fill": True},
        _glass(408, 54, 376, 280, accent="$accent2"), T("[ GPU // LIVE ]", 420, 64, 160, 26, 17, "$accent2", NUM),
        {"type": "brand", "device": "gpu", "x": 584, "y": 62, "w": 184, "h": 28, "color": "$text"},
        {"type": "gauge", "value": "gpu_percent", "x": 416, "y": 102, "w": 150, "h": 150, "color": "$accent2", "bg": "#00C8FF1A", "label": "LOAD", "warn_at": 90, "font": NUM},
        T("{gpu_temp:.0f}℃", 576, 104, 192, 62, 48, "$text", NUM), T("PWR  {gpu_power} W", 576, 170, 192, 30, 22, "$accent2", NUM),
        T("VRAM {gpu_mem_used}/{gpu_mem_total} GB · FAN {gpu_fan:.0f}%", 576, 208, 200, 26, 15, "$muted"),
        {"type": "graph", "value": "gpu_temp", "x": 576, "y": 240, "w": 194, "h": 46, "color": "$accent2", "min": 25, "max": 100, "thickness": 2, "fill": True},
        _glass(16, 350, 768, 108), T("[ MEMORY ]", 32, 360, 180, 26, 17, "$accent", NUM),
        T("{ram_percent:.0f}%", 30, 388, 220, 50, 44, "$accent2", NUM), T("{ram_used} / {ram_total} GB", 480, 400, 280, 34, 24, "$text", NUM, "right"),
        {"type": "bar", "value": "ram_percent", "x": 32, "y": 438, "w": 736, "h": 8, "color": "$accent", "bg": "#00FF9C1A", "radius": 1, "warn_at": 90},
    ]
    return _mark({"name": "极客 · 主机遥测", "duration": 15, "enabled": True, "background": dict(BG), "widgets": w}, "geek", "geek_host")


def _geek_net():
    w = [
        T("// NETWORK OPERATIONS", 26, 10, 470, 34, 22, "$accent", NUM), T("{time}", 642, 8, 132, 38, 32, "$accent2", NUM, "right"),
        _glass(16, 54, 376, 150), T("[ DOWNLINK ]", 30, 64, 180, 26, 17, "$accent", NUM),
        T("{net_down:.2f} MB/s", 28, 98, 350, 46, 35, "$accent", NUM),
        T("↑ {net_up:.2f} MB/s", 30, 150, 340, 38, 27, "$accent2", NUM),
        _glass(408, 54, 376, 150, accent="$accent2"), T("[ ICMP PROBE ]", 422, 64, 200, 26, 17, "$accent2", NUM),
        T("{ping_ms} ms", 420, 102, 190, 56, 44, "$accent", NUM), T("JITTER {ping_jitter_ms} ms", 592, 114, 176, 26, 18, "$text", NUM, "right"),
        T("LOSS {ping_loss}%", 592, 148, 176, 26, 18, "$muted", NUM, "right"),
        _glass(16, 218, 768, 246), T("[ BLOCK DEVICE I/O ]", 30, 228, 300, 28, 18, "$accent", NUM),
        T("READ  {disk_read_kbps:.2f} MB/s", 30, 262, 350, 32, 24, "$accent", NUM),
        T("WRITE {disk_write_kbps:.2f} MB/s", 402, 262, 360, 32, 24, "$accent2", NUM),
        {"type": "drives", "x": 30, "y": 302, "w": 740, "h": 148, "max": 3, "size": 20, "bar": "$accent", "muted": "$muted", "color": "$text", "warn_at": 90},
    ]
    return _mark({"name": "极客 · 网络终端", "duration": 15, "enabled": True, "background": dict(BG), "widgets": w}, "geek", "geek_net")


def _geek_game():
    # 游戏 HUD：直角遥测框与超大帧率，和苹果主题的磨砂小组件形成明显区别。
    w = [
        _glass(196, 16, 408, 328, accent="$accent"), T("[ FRAME RATE // LIVE ]", 214, 28, 372, 26, 16, "$muted", NUM, "center"),
        T("{fps} FPS", 204, 62, 392, 108, 86, "$accent", NUM, "center"), T("[ {fps_app} ]", 210, 180, 380, 30, 22, "$accent2", NUM, "center"),
        T("{frametime}", 214, 252, 108, 38, 30, "$text", NUM, "center"), T("FRAME ms", 214, 294, 108, 22, 13, "$muted", NUM, "center"),
        T("{cpu_power}", 362, 252, 108, 38, 30, "$accent", NUM, "center"), T("CPU W", 362, 294, 108, 22, 13, "$muted", NUM, "center"),
        T("{gpu_power}", 510, 252, 108, 38, 30, "$accent2", NUM, "center"), T("GPU W", 510, 294, 108, 22, 13, "$muted", NUM, "center"),
        _glass(16, 16, 172, 328), {"type": "brand", "device": "cpu", "x": 28, "y": 27, "w": 148, "h": 29, "color": "$text", "font": NUM, "style": "badge"},
        T("{cpu_percent:.0f}%", 20, 72, 164, 66, 54, "$accent", NUM, "center"), T("{cpu_temp}℃", 20, 140, 164, 46, 34, "$text", NUM, "center"),
        {"type": "graph", "value": "cpu_temp", "x": 28, "y": 194, "w": 148, "h": 72, "color": "$accent", "min": 25, "max": 100, "thickness": 2, "fill": True},
        T("{cpu_freq} MHz", 20, 286, 164, 28, 17, "$muted", NUM, "center"),
        _glass(612, 16, 172, 328, accent="$accent2"), {"type": "brand", "device": "gpu", "x": 624, "y": 27, "w": 148, "h": 29, "color": "$text", "font": NUM, "style": "badge"},
        T("{gpu_percent:.0f}%", 616, 72, 164, 66, 54, "$accent2", NUM, "center"), T("{gpu_temp:.0f}℃", 616, 140, 164, 46, 34, "$text", NUM, "center"),
        {"type": "graph", "value": "gpu_temp", "x": 624, "y": 194, "w": 148, "h": 72, "color": "$accent2", "min": 25, "max": 100, "thickness": 2, "fill": True},
        T("VRAM {gpu_mem_used}/{gpu_mem_total} GB", 616, 286, 164, 28, 15, "$muted", NUM, "center"),
        _glass(16, 360, 768, 104), T("[ MEMORY ]", 32, 370, 180, 24, 16, "$accent", NUM),
        T("{ram_used} / {ram_total} GB", 32, 398, 420, 36, 25, "$text", NUM), T("{ram_percent:.0f}%", 566, 394, 202, 42, 31, "$accent2", NUM, "right"),
        {"type": "bar", "value": "ram_percent", "x": 32, "y": 442, "w": 736, "h": 8, "color": "$accent", "bg": "#00FF9C1A", "radius": 1, "warn_at": 90},
    ]
    return _mark({"name": "极客 · 游戏 HUD", "duration": 15, "enabled": True, "auto_on_game": True, "background": dict(BG), "widgets": w}, "geek", "geek_game")


def _geek_audio():
    return _theme_player("geek", "极客 · 音乐终端", "theme_geek_audio", "geek_audio")


# ------------------------------------------------------------------ 赛博霓虹
def _neon_frame(x, y, w, h, accent="$accent", radius=18):
    return {"type": "panel", "x": x, "y": y, "w": w, "h": h, "fill": "#100726CE",
            "outline": accent, "outline_width": 2, "radius": radius}


def _neon_pulse():
    w = [
        _neon_frame(16, 16, 300, 448, radius=24), T("NEON//PULSE", 34, 30, 264, 28, 18, "$accent2", NUM),
        T("{time}", 24, 92, 284, 112, 88, "$accent2", NUM, "center"), T("{date}  {weekday}", 28, 212, 276, 32, 19, "$text", align="center"),
        {"type": "weather_icon", "x": 112, "y": 286, "w": 86, "h": 82, "color": "$text", "color2": "$accent2"},
        T("{weather_temp}°", 196, 296, 96, 58, 46, "$accent2", NUM), T("{weather_city}  ·  {weather_desc}", 30, 386, 272, 30, 18, "$muted", align="center"),
        _neon_frame(332, 16, 220, 216), T("CPU // CORE", 352, 32, 180, 26, 16, "$accent", NUM),
        T("{cpu_percent:.0f}%", 348, 62, 188, 62, 52, "$accent", NUM, "center"), T("{cpu_temp}℃", 350, 126, 184, 32, 26, "$text", NUM, "center"),
        T("{cpu_power} W", 350, 162, 184, 24, 17, "$muted", NUM, "center"),
        {"type": "graph", "value": "cpu_percent", "x": 352, "y": 190, "w": 180, "h": 30, "color": "$accent", "min": 0, "max": 100, "thickness": 2, "fill": True},
        _neon_frame(568, 16, 216, 216, accent="$accent2"), T("GPU // CORE", 588, 32, 176, 26, 16, "$accent2", NUM),
        T("{gpu_percent:.0f}%", 584, 62, 184, 62, 52, "$accent2", NUM, "center"), T("{gpu_temp:.0f}℃", 586, 126, 180, 32, 26, "$text", NUM, "center"),
        T("VRAM {gpu_mem_used}/{gpu_mem_total} GB", 584, 162, 184, 24, 14, "$muted", NUM, "center"),
        {"type": "graph", "value": "gpu_percent", "x": 586, "y": 190, "w": 180, "h": 30, "color": "$accent2", "min": 0, "max": 100, "thickness": 2, "fill": True},
        _neon_frame(332, 248, 220, 216, accent="$accent2"), T("RAM // MEMORY", 352, 264, 180, 26, 16, "$accent2", NUM),
        T("{ram_percent:.0f}%", 348, 300, 188, 62, 52, "$accent2", NUM, "center"), T("{ram_used} / {ram_total} GB", 350, 370, 184, 28, 20, "$text", NUM, "center"),
        {"type": "graph", "value": "ram_percent", "x": 352, "y": 414, "w": 180, "h": 36, "color": "$accent2", "min": 0, "max": 100, "thickness": 2, "fill": True},
        _neon_frame(568, 248, 216, 216), T("NET // LINK", 588, 264, 176, 26, 16, "$accent", NUM),
        T("↓ {net_down:.2f}", 584, 304, 184, 38, 29, "$accent", NUM, "center"), T("↑ {net_up:.2f} MB/s", 584, 346, 184, 28, 19, "$accent2", NUM, "center"),
        {"type": "graph", "value": "net_down", "x": 586, "y": 380, "w": 180, "h": 34, "color": "$accent", "min": 0, "max": "auto", "thickness": 2, "fill": True},
        T("{ping_ms} ms PING", 584, 426, 184, 28, 19, "$text", NUM, "center"),
    ]
    return _mark({"name": "霓虹 · 系统脉冲", "duration": 15, "enabled": True, "background": dict(BG), "widgets": w}, "neon", "neon_pulse")


def _adopt(layout_id, theme, name, auto=False):
    screen = LAYOUTS[layout_id][2]()
    screen.update(name=_bare_name(name), duration=15, enabled=True, theme_id=theme, preset_id=f"theme_{theme}_{layout_id}",
                  preset_version=13 if layout_id == "music_stage" else 2, skin=PRESET_THEMES[theme]["skin"])
    role = {"hardware": "hardware", "network": "network", "weather_life": "weather", "game": "game", "music_stage": "music", "dashboard": "status", "clock": "clock"}.get(layout_id, "status")
    screen["theme_role"] = role
    if auto:
        screen["auto_on_game"] = True
    apply_screen_background(screen, theme, role, "%s_%s" % (theme, layout_id))
    if layout_id == "music_stage":
        music_designs.apply(screen, theme)
    return screen


def _neon_game():
    screen = _geek_game()
    for widget in screen["widgets"]:
        if widget.get("type") == "panel":
            widget["radius"] = 18
            widget["outline_width"] = 2
            widget["fill"] = "#100726CE"
    screen.update(name="游戏", duration=15, theme_id="neon", preset_id="theme_neon_game", preset_version=2,
                  skin=PRESET_THEMES["neon"]["skin"])
    screen["theme_role"] = "game"
    return apply_screen_background(screen, "neon", "game", "neon_game")


# ------------------------------------------------------------------ 森系自然
def _forest_card(x, y, w, h, radius=28):
    return {"type": "panel", "x": x, "y": y, "w": w, "h": h, "fill": "#10281FDB",
            "outline": "#9BD8A52E", "outline_width": 1, "radius": radius}


def _forest_day():
    w = [
        _forest_card(16, 16, 408, 234, 32), T("{time}", 36, 42, 368, 116, 92, "$text", TITLE, "center"),
        T("{date}  {weekday}", 36, 164, 368, 34, 24, "$accent", align="center"),
        _forest_card(440, 16, 344, 234, 32), {"type": "weather_icon", "x": 478, "y": 56, "w": 112, "h": 104, "color": "$text", "color2": "$accent2"},
        T("{weather_temp}°", 588, 58, 150, 88, 70, "$accent2", NUM), T("{weather_desc}", 588, 152, 160, 34, 26, "$text", TITLE), T("{weather_city}", 588, 190, 150, 28, 18, "$muted"),
        _forest_card(16, 270, 184, 194), T("处理器温度", 32, 290, 152, 28, 18, "$muted", align="center"), T("{cpu_temp}℃", 24, 344, 168, 66, 52, "$accent", NUM, "center"),
        {"type": "graph", "value": "cpu_temp", "x": 32, "y": 414, "w": 152, "h": 34, "color": "$accent", "min": 0, "max": "auto", "thickness": 2, "fill": True},
        _forest_card(214, 270, 184, 194), T("显卡温度", 230, 290, 152, 28, 18, "$muted", align="center"), T("{gpu_temp:.0f}℃", 222, 344, 168, 66, 52, "$accent2", NUM, "center"),
        {"type": "graph", "value": "gpu_temp", "x": 230, "y": 414, "w": 152, "h": 34, "color": "$accent2", "min": 0, "max": "auto", "thickness": 2, "fill": True},
        _forest_card(412, 270, 184, 194), T("内存占用", 428, 290, 152, 28, 18, "$muted", align="center"), T("{ram_percent:.0f}%", 420, 344, 168, 66, 52, "$text", NUM, "center"),
        {"type": "graph", "value": "ram_percent", "x": 428, "y": 414, "w": 152, "h": 34, "color": "$accent", "min": 0, "max": 100, "thickness": 2, "fill": True},
        _forest_card(610, 270, 174, 194), T("实时下载", 626, 290, 142, 28, 18, "$muted", align="center"), T("{net_down:.2f} MB/s", 616, 348, 162, 48, 28, "$accent", NUM, "center"),
        {"type": "graph", "value": "net_down", "x": 626, "y": 408, "w": 142, "h": 38, "color": "$accent", "min": 0, "max": "auto", "thickness": 2, "fill": True},
    ]
    return _mark({"name": "森系 · 晨间", "duration": 20, "enabled": True, "background": dict(BG), "widgets": w}, "forest", "forest_day")


def _forest_vitals():
    w = [
        T("{time}", 34, 26, 150, 40, 30, "$accent", NUM), T("森系 · 运行状态", 184, 28, 300, 38, 26, "$text", TITLE),
        _forest_card(16, 82, 376, 188, 30), T("处理器占用", 36, 98, 220, 28, 19, "$muted"),
        {"type": "gauge", "value": "cpu_percent", "x": 26, "y": 120, "w": 150, "h": 140, "color": "$accent", "bg": "#9BD8A520", "label": "CPU", "warn_at": 90, "font": NUM},
        T("{cpu_freq} MHz", 188, 142, 180, 36, 25, "$text", NUM), T("{cpu_cores}", 188, 190, 180, 28, 18, "$muted"),
        {"type": "graph", "value": "cpu_temp", "x": 188, "y": 228, "w": 180, "h": 30, "color": "$accent", "min": 25, "max": 100, "thickness": 2, "fill": True},
        _forest_card(408, 82, 376, 188, 30), T("显卡占用", 428, 98, 220, 28, 19, "$muted"),
        {"type": "gauge", "value": "gpu_percent", "x": 418, "y": 120, "w": 150, "h": 140, "color": "$accent2", "bg": "#E7B76A20", "label": "GPU", "warn_at": 90, "font": NUM},
        T("{gpu_mem_used}/{gpu_mem_total} GB", 580, 150, 180, 34, 23, "$text", NUM), T("显存 · 风扇 {gpu_fan:.0f}%", 580, 194, 180, 28, 17, "$muted"),
        {"type": "graph", "value": "gpu_temp", "x": 580, "y": 228, "w": 180, "h": 30, "color": "$accent2", "min": 25, "max": 100, "thickness": 2, "fill": True},
        _forest_card(16, 286, 768, 178, 30), T("内存  {ram_used} / {ram_total} GB", 36, 304, 420, 32, 23, "$text", NUM), T("{ram_percent:.0f}%", 600, 304, 164, 32, 23, "$accent", NUM, "right"),
        # 内存只保留信息量更高的走势图，并接管原进度条的空间，避免同值重复。
        {"type": "graph", "value": "ram_percent", "x": 38, "y": 350, "w": 724, "h": 40, "color": "$accent", "min": 0, "max": 100, "thickness": 2, "fill": True},
        T("CPU {cpu_temp}℃   ·   GPU {gpu_temp:.0f}℃   ·   已运行 {uptime}", 36, 394, 724, 34, 20, "$muted", align="center"),
    ]
    return _mark({"name": "森系 · 健康", "duration": 15, "enabled": True, "background": dict(BG), "widgets": w}, "forest", "forest_vitals")


# ------------------------------------------------------------------ 暖阳日落
def _sunset_card(x, y, w, h, radius=28):
    return {"type": "panel", "x": x, "y": y, "w": w, "h": h, "fill": "#2A1725D6",
            "outline": "#FFD27D26", "outline_width": 1, "radius": radius}


def _sunset_evening():
    w = [
        T("{time}", 38, 38, 500, 158, 136, "$text", TITLE), T("{date}   {weekday}", 46, 210, 500, 40, 27, "$accent"),
        {"type": "weather_icon", "x": 572, "y": 48, "w": 118, "h": 110, "color": "$text", "color2": "$accent2"},
        T("{weather_temp}°", 668, 56, 112, 76, 58, "$accent2", NUM, "right"), T("{weather_desc} · {weather_city}", 544, 158, 228, 32, 22, "$muted", align="right"),
        T("已运行 {uptime}", 544, 202, 228, 28, 17, "$muted", align="right"),
        _sunset_card(16, 294, 184, 170), T("CPU", 34, 312, 148, 26, 17, "$muted", NUM, "center"), T("{cpu_temp}℃", 25, 354, 166, 62, 46, "$accent", NUM, "center"),
        {"type": "graph", "value": "cpu_temp", "x": 28, "y": 418, "w": 160, "h": 30, "color": "$accent", "min": 0, "max": "auto", "thickness": 2, "fill": True},
        _sunset_card(214, 294, 184, 170), T("GPU", 232, 312, 148, 26, 17, "$muted", NUM, "center"), T("{gpu_temp:.0f}℃", 223, 354, 166, 62, 46, "$accent2", NUM, "center"),
        {"type": "graph", "value": "gpu_temp", "x": 226, "y": 418, "w": 160, "h": 30, "color": "$accent2", "min": 0, "max": "auto", "thickness": 2, "fill": True},
        _sunset_card(412, 294, 184, 170), T("RAM", 430, 312, 148, 26, 17, "$muted", NUM, "center"), T("{ram_percent:.0f}%", 421, 354, 166, 62, 46, "$text", NUM, "center"),
        {"type": "graph", "value": "ram_percent", "x": 424, "y": 418, "w": 160, "h": 30, "color": "$accent2", "min": 0, "max": 100, "thickness": 2, "fill": True},
        _sunset_card(610, 294, 174, 170), T("NET", 628, 312, 138, 26, 17, "$muted", NUM, "center"), T("{net_down:.2f} MB/s", 617, 350, 160, 42, 26, "$accent", NUM, "center"),
        {"type": "graph", "value": "net_down", "x": 626, "y": 414, "w": 142, "h": 34, "color": "$accent", "min": 0, "max": "auto", "thickness": 2, "fill": True},
    ]
    return _mark({"name": "日落 · 晚风", "duration": 20, "enabled": True, "background": dict(BG), "widgets": w}, "sunset", "sunset_evening")


def _sunset_game():
    screen = _adopt("game", "sunset", "日落 · 游戏", auto=True)
    for widget in screen["widgets"]:
        if widget.get("type") == "panel":
            widget["radius"] = 28
    return screen


def _sunset_weather():
    screen = _adopt("weather_life", "sunset", "日落 · 天气")
    for widget in screen["widgets"]:
        if widget.get("type") == "panel":
            widget["radius"] = 28
    return screen


# ------------------------------------------------------------------ 高达主题
def _armor(x, y, w, h, accent="$accent", fill="#0A182AE6", radius=5, width=2):
    return {"type": "panel", "x": x, "y": y, "w": w, "h": h, "fill": fill, "outline": accent,
            "outline_width": width, "radius": radius}


def _armor_title(text, accent="$accent"):
    """高达主题的白底三色识别条。"""
    ink = "#081527"
    return [P(16, 14, 768, 50, radius=6, fill="#EAF2FF", outline="#FFFFFF", outline_width=1),
            {"type": "panel", "x": 24, "y": 22, "w": 9, "h": 34, "fill": "#3D9BFF", "radius": 2},
            {"type": "panel", "x": 36, "y": 22, "w": 9, "h": 34, "fill": "#FFD447", "radius": 2},
            {"type": "panel", "x": 48, "y": 22, "w": 9, "h": 34, "fill": "#FF4D4D", "radius": 2},
            T(text, 76, 22, 500, 36, 27, ink, TITLE),
            T("{time}", 594, 20, 172, 40, 32, ink, NUM, "right")]


def _gundam_armor():
    w = _armor_title("高达 // 主控装甲")
    w += [
        _armor(16, 78, 376, 184, "$accent"), T("CPU // 主动力", 30, 90, 140, 28, 19, "$accent", TITLE),
        {"type": "brand", "device": "cpu", "x": 170, "y": 92, "w": 78, "h": 23, "show_name": False, "style": "badge", "color": "$text"},
        {"type": "deco", "style": "chip", "x": 306, "y": 90, "w": 68, "h": 52, "color": "#3D9BFFE6", "color2": "#FFD447FF"},
        {"type": "gauge", "value": "cpu_percent", "x": 28, "y": 128, "w": 126, "h": 126, "color": "$accent", "bg": "#3D9BFF1F",
         "label": "CPU", "warn_at": 90, "font": NUM},
        T("{cpu_temp}℃", 166, 122, 204, 48, 42, "$text", NUM),
        T("功耗 {cpu_power} W", 168, 172, 190, 28, 21, "$accent2", NUM),
        T("{cpu_freq} MHz · {cpu_cores}", 168, 204, 204, 24, 15, "$muted", NUM),
        {"type": "graph", "value": "cpu_temp", "x": 168, "y": 232, "w": 200, "h": 26, "color": "$accent", "min": 25, "max": 100, "thickness": 2, "fill": True},
        _armor(408, 78, 376, 184, "$accent2"), T("GPU // 火力控制", 422, 90, 164, 28, 19, "$accent2", TITLE),
        {"type": "brand", "device": "gpu", "x": 590, "y": 92, "w": 78, "h": 23, "show_name": False, "style": "badge", "color": "$text"},
        {"type": "deco", "style": "gpu_card", "x": 700, "y": 88, "w": 66, "h": 48, "color": "#FFD447E6", "color2": "#62E4FFEE", "speed": 1.0},
        {"type": "gauge", "value": "gpu_percent", "x": 420, "y": 128, "w": 126, "h": 126, "color": "$accent2", "bg": "#FFD4471A",
         "label": "GPU", "warn_at": 90, "font": NUM},
        T("{gpu_temp:.0f}℃", 558, 122, 194, 46, 42, "$text", NUM),
        T("功耗 {gpu_power} W", 560, 170, 190, 26, 21, "$accent2", NUM),
        T("显存 {gpu_mem_used}/{gpu_mem_total} GB", 560, 200, 208, 22, 15, "$muted", NUM),
        {"type": "graph", "value": "gpu_temp", "x": 560, "y": 226, "w": 200, "h": 30, "color": "$accent2", "min": 25, "max": 100, "thickness": 2, "fill": True},
        _armor(16, 278, 376, 186, "$accent"), T("RAM // 能量储备", 32, 292, 260, 26, 18, "$accent", TITLE),
        T("{ram_percent:.0f}%", 28, 322, 190, 68, 56, "$accent2", NUM),
        T("{ram_used} / {ram_total} GB", 198, 344, 178, 32, 24, "$text", NUM, "right"),
        {"type": "graph", "value": "ram_percent", "x": 32, "y": 400, "w": 344, "h": 30, "color": "$accent", "min": 0, "max": 100, "thickness": 2, "fill": True},
        T("已运行 {uptime}", 190, 432, 186, 24, 16, "$muted", NUM, "right"),
        _armor(408, 278, 376, 186, "$accent2"), T("通讯 // UPLINK", 424, 292, 260, 26, 18, "$accent2", TITLE),
        T("↓ {net_down:.2f} MB/s", 424, 318, 344, 32, 27, "$accent", NUM),
        T("↑ {net_up:.2f} MB/s", 424, 352, 344, 28, 22, "$text", NUM),
        T("延迟 {ping_ms} ms  ·  抖动 {ping_jitter_ms} ms", 424, 384, 344, 26, 17, "$accent2", NUM),
        {"type": "graph", "value": "net_down", "x": 424, "y": 416, "w": 344, "h": 34, "color": "$accent", "min": 0, "max": "auto", "thickness": 2, "fill": True},
    ]
    return _mark({"name": "高达 · 主控装甲", "duration": 18, "enabled": True, "background": dict(BG), "widgets": w}, "gundam", "gundam_armor")


def _gundam_battle():
    ink = "#081527"
    w = [
        {"type": "panel", "x": 16, "y": 12, "w": 768, "h": 34, "fill": "#FFD447", "radius": 4, "outline": "#FFF0A8", "outline_width": 1},
        {"type": "panel", "x": 24, "y": 18, "w": 8, "h": 22, "fill": "#FF4D4D", "radius": 1},
        {"type": "panel", "x": 38, "y": 18, "w": 8, "h": 22, "fill": "#3D9BFF", "radius": 1},
        T("战斗姿态 // BATTLE MODE", 60, 18, 520, 26, 20, ink, TITLE), T("{time}", 618, 18, 148, 26, 22, ink, NUM, "right"),
        _armor(16, 58, 172, 284, "$accent"), T("CPU // 左翼", 28, 70, 148, 26, 17, "$accent", TITLE),
        {"type": "deco", "style": "chip", "x": 52, "y": 92, "w": 100, "h": 76, "color": "#67B8FFE6", "color2": "#FFD447FF"},
        T("{cpu_percent:.0f}%", 24, 174, 156, 62, 50, "$accent", NUM, "center"),
        T("{cpu_temp}℃", 24, 238, 156, 40, 30, "$text", NUM, "center"),
        T("{cpu_freq} MHz", 22, 286, 160, 28, 18, "$muted", NUM, "center"),
        _armor(612, 58, 172, 284, "$accent2"), T("GPU // 右翼", 624, 70, 148, 26, 17, "$accent2", TITLE),
        {"type": "deco", "style": "gpu_card", "x": 650, "y": 90, "w": 104, "h": 68, "color": "#FFD447E6", "color2": "#62E4FFEE", "speed": 1.15},
        T("{gpu_percent:.0f}%", 620, 174, 156, 62, 50, "$accent2", NUM, "center"),
        T("{gpu_temp:.0f}℃", 620, 238, 156, 40, 30, "$text", NUM, "center"),
        T("显存 {gpu_mem_used}/{gpu_mem_total} GB", 620, 286, 156, 26, 15, "$muted", NUM, "center"),
        _armor(196, 58, 408, 284, "$accent2", fill="#071426EB", radius=6),
        {"type": "panel", "x": 218, "y": 76, "w": 34, "h": 4, "fill": "$accent", "radius": 1},
        {"type": "panel", "x": 548, "y": 76, "w": 34, "h": 4, "fill": "$accent2", "radius": 1},
        T("TARGET // 机体锁定", 220, 76, 360, 28, 19, "$accent2", TITLE, "center"),
        T("{fps}", 204, 106, 392, 98, 88, "$accent2", NUM, "center"), T("FPS", 204, 214, 392, 26, 21, "$text", NUM, "center"),
        T("{fps_app}", 218, 250, 364, 30, 21, "$accent", NUM, "center"),
        T("{frametime} ms", 210, 290, 120, 30, 25, "$text", NUM, "center"),
        T("CPU {cpu_power} W", 330, 292, 132, 28, 19, "$accent", NUM, "center"),
        T("GPU {gpu_power} W", 462, 292, 136, 28, 19, "$accent2", NUM, "center"),
        _armor(16, 354, 768, 112, "$accent"), T("RAM // 作战内存", 32, 366, 300, 24, 17, "$accent", TITLE),
        T("{ram_used} / {ram_total} GB", 32, 392, 430, 38, 28, "$text", NUM),
        T("{ram_percent:.0f}%", 606, 390, 162, 38, 30, "$accent2", NUM, "right"),
        {"type": "graph", "value": "ram_percent", "x": 32, "y": 426, "w": 736, "h": 30, "color": "$accent", "min": 0, "max": 100, "thickness": 2, "fill": True},
    ]
    return _mark({"name": "高达 · 战斗姿态", "duration": 15, "enabled": True, "auto_on_game": True, "background": dict(BG), "widgets": w}, "gundam", "gundam_battle")


def _gundam_maintenance():
    w = _armor_title("基地整备 // HANGAR")
    w += [
        _armor(16, 78, 376, 184, "$accent"), T("CPU // 矢量整备舱", 30, 90, 220, 28, 19, "$accent", TITLE),
        {"type": "brand", "device": "cpu", "x": 266, "y": 92, "w": 90, "h": 24, "show_name": False, "style": "badge", "color": "$text"},
        {"type": "deco", "style": "chip", "x": 32, "y": 116, "w": 128, "h": 100, "color": "#67B8FFEB", "color2": "#FFD447FF"},
        T("{cpu_temp}℃", 184, 116, 196, 60, 48, "$text", NUM),
        T("功耗 {cpu_power} W", 186, 180, 188, 30, 23, "$accent2", NUM),
        T("{cpu_freq} MHz · {cpu_cores}", 186, 218, 194, 28, 17, "$muted", NUM),
        _armor(408, 78, 376, 184, "$warn"), T("RAM // 装甲储能", 424, 90, 320, 28, 19, "$warn", TITLE),
        T("{ram_percent:.0f}%", 420, 122, 170, 68, 56, "$accent2", NUM),
        T("{ram_used} / {ram_total} GB", 584, 146, 184, 34, 23, "$text", NUM, "right"),
        {"type": "graph", "value": "ram_percent", "x": 424, "y": 200, "w": 344, "h": 24, "color": "$warn", "min": 0, "max": 100, "thickness": 2, "fill": True},
        T("主机 {hostname}", 424, 228, 160, 24, 14, "$muted", NUM, fit=True),
        T("已运行 {uptime}", 588, 228, 180, 24, 14, "$muted", NUM, "right", fit=True),
        _armor(16, 276, 768, 188, "$accent2"), T("GPU // 矢量整备舱", 36, 290, 220, 30, 20, "$accent2", TITLE),
        {"type": "brand", "device": "gpu", "x": 270, "y": 292, "w": 90, "h": 24, "show_name": False, "style": "badge", "color": "$text"},
        {"type": "deco", "style": "gpu_card", "x": 38, "y": 310, "w": 248, "h": 148, "color": "#FFD447EE", "color2": "#62E4FFFF", "speed": 1.0},
        T("{gpu_temp:.0f}℃", 320, 318, 196, 66, 54, "$text", NUM),
        T("功耗 {gpu_power} W", 534, 326, 224, 34, 27, "$accent2", NUM),
        T("风扇 {gpu_fan:.0f}% · {gpu_clock:.0f} MHz", 536, 366, 222, 28, 18, "$muted", NUM),
        T("显存 {gpu_mem_used} / {gpu_mem_total} GB", 320, 394, 260, 32, 23, "$accent", NUM),
        {"type": "graph", "value": "gpu_percent", "x": 320, "y": 426, "w": 416, "h": 32, "color": "$accent2", "min": 0, "max": 100, "thickness": 2, "fill": True},
    ]
    return _mark({"name": "高达 · 基地整备", "duration": 18, "enabled": True, "background": dict(BG), "widgets": w}, "gundam", "gundam_maintenance")


# ------------------------------------------------------------------ EVE 深空主题
def _eve_card(x, y, w, h, accent="#62E4FF38", radius=24, fill="#081426D4", width=1):
    return {"type": "panel", "x": x, "y": y, "w": w, "h": h, "fill": fill, "outline": accent,
            "outline_width": width, "radius": radius}


def _eve_bridge():
    w = [
        _eve_card(24, 24, 304, 432, "#62E4FF3D", 30, "#071426DA"),
        T("EVE // 舰桥", 48, 42, 256, 32, 22, "$accent", TITLE),
        {"type": "deco", "style": "orbit", "x": 64, "y": 72, "w": 224, "h": 146, "color": "#62E4FFC8", "color2": "#FFB86BFF", "count": 3, "speed": 1.0},
        T("{time}", 42, 220, 268, 104, 88, "$text", NUM, "center"),
        T("{date}   {weekday}", 44, 320, 264, 32, 21, "$accent", align="center"),
        {"type": "weather_icon", "x": 56, "y": 370, "w": 52, "h": 52, "color": "$text", "color2": "$accent2"},
        T("{weather_temp}°", 116, 370, 96, 48, 36, "$accent2", NUM),
        T("{weather_desc} · {weather_city}", 214, 380, 106, 28, 17, "$muted", align="right"),
        _eve_card(348, 24, 206, 170, "#62E4FF55", 26, "#07162BDD"), T("CPU // 聚变核心", 364, 38, 178, 28, 18, "$accent", TITLE),
        T("{cpu_percent:.0f}%", 358, 68, 186, 62, 52, "$accent", NUM, "center"),
        T("{cpu_temp}℃ · {cpu_freq} MHz", 360, 134, 182, 26, 17, "$text", NUM, "center"),
        {"type": "graph", "value": "cpu_percent", "x": 362, "y": 166, "w": 178, "h": 24, "color": "$accent", "min": 0, "max": 100, "thickness": 2, "fill": True},
        _eve_card(570, 24, 206, 170, "#FFB86B55", 26, "#07162BDD"), T("GPU // 曲率核心", 586, 38, 178, 28, 18, "$accent2", TITLE),
        T("{gpu_percent:.0f}%", 580, 68, 186, 62, 52, "$accent2", NUM, "center"),
        T("{gpu_temp:.0f}℃ · {gpu_power} W", 582, 134, 182, 26, 17, "$text", NUM, "center"),
        {"type": "graph", "value": "gpu_percent", "x": 584, "y": 166, "w": 178, "h": 24, "color": "$accent2", "min": 0, "max": 100, "thickness": 2, "fill": True},
        _eve_card(348, 210, 206, 150, "#62E4FF3D", 26, "#07162BD6"), T("MEM // 记忆矩阵", 364, 224, 178, 26, 18, "$accent", TITLE),
        T("{ram_percent:.0f}%", 358, 254, 186, 52, 42, "$text", NUM, "center"),
        T("{ram_used} / {ram_total} GB", 362, 306, 178, 24, 17, "$muted", NUM, "center"),
        {"type": "graph", "value": "ram_percent", "x": 362, "y": 334, "w": 178, "h": 22, "color": "$accent", "min": 0, "max": 100, "thickness": 2, "fill": True},
        _eve_card(570, 210, 206, 150, "#FFB86B3D", 26, "#07162BD6"), T("LINK // 量子链路", 586, 224, 178, 26, 18, "$accent2", TITLE),
        T("↓ {net_down:.2f} MB/s", 582, 260, 182, 30, 24, "$accent", NUM, "center"),
        T("↑ {net_up:.2f} MB/s", 582, 298, 182, 28, 22, "$text", NUM, "center"),
        {"type": "graph", "value": "net_down", "x": 582, "y": 332, "w": 182, "h": 24, "color": "$accent", "min": 0, "max": "auto", "thickness": 2, "fill": True},
        _eve_card(348, 376, 428, 80, "#62E4FF38", 24, "#07162BD6"),
        T("延迟 {ping_ms} ms  ·  抖动 {ping_jitter_ms} ms  ·  丢包 {ping_loss}%", 360, 400, 404, 30, 18, "$muted", NUM, "center"),
    ]
    return _mark({"name": "EVE · 舰桥星图", "duration": 20, "enabled": True, "background": dict(BG), "widgets": w}, "eve", "eve_bridge")


def _eve_warp():
    w = [
        T("WARP // 跃迁战斗", 28, 18, 480, 34, 24, "$accent", TITLE), T("{time}", 632, 18, 140, 34, 26, "$accent2", NUM, "right"),
        _eve_card(202, 64, 396, 286, "#62E4FF59", 38, "#061224D8", 2),
        {"type": "deco", "style": "orbit", "x": 262, "y": 86, "w": 276, "h": 210, "color": "#62E4FFB8", "color2": "#FFB86BFF", "count": 3, "speed": 1.35},
        T("{fps}", 220, 114, 360, 98, 88, "$accent2", NUM, "center"), T("FPS", 220, 218, 360, 26, 22, "$accent2", NUM, "center"),
        T("{fps_app}", 244, 252, 312, 30, 21, "$accent", NUM, "center"),
        T("{frametime} ms", 250, 300, 300, 32, 24, "$text", NUM, "center"),
        _eve_card(24, 84, 162, 266, "#62E4FF4D", 26, "#07162BD9"), {"type": "brand", "device": "cpu", "x": 38, "y": 98, "w": 138, "h": 29, "color": "$text", "font": NUM, "style": "badge"},
        T("{cpu_percent:.0f}%", 28, 144, 154, 60, 48, "$accent", NUM, "center"), T("{cpu_temp}℃", 28, 206, 154, 38, 28, "$text", NUM, "center"),
        {"type": "graph", "value": "cpu_temp", "x": 38, "y": 252, "w": 134, "h": 48, "color": "$accent", "min": 25, "max": 100, "thickness": 2, "fill": True},
        T("{cpu_power} W", 30, 312, 150, 26, 19, "$accent2", NUM, "center"),
        _eve_card(614, 84, 162, 266, "#FFB86B4D", 26, "#07162BD9"), {"type": "brand", "device": "gpu", "x": 628, "y": 98, "w": 138, "h": 29, "color": "$text", "font": NUM, "style": "badge"},
        T("{gpu_percent:.0f}%", 618, 144, 154, 60, 48, "$accent2", NUM, "center"), T("{gpu_temp:.0f}℃", 618, 206, 154, 38, 28, "$text", NUM, "center"),
        {"type": "graph", "value": "gpu_temp", "x": 628, "y": 252, "w": 134, "h": 48, "color": "$accent2", "min": 25, "max": 100, "thickness": 2, "fill": True},
        T("{gpu_power} W", 620, 312, 150, 26, 19, "$accent2", NUM, "center"),
        _eve_card(24, 366, 752, 90, "#62E4FF3D", 24, "#07162BD6"),
        T("内存  {ram_used} / {ram_total} GB", 44, 378, 420, 30, 21, "$text", NUM), T("{ram_percent:.0f}%", 602, 378, 152, 30, 21, "$accent2", NUM, "right"),
        {"type": "bar", "value": "ram_percent", "x": 44, "y": 426, "w": 712, "h": 10, "color": "$accent", "bg": "#62E4FF20", "radius": 5, "warn_at": 90},
    ]
    return _mark({"name": "EVE · 跃迁战斗", "duration": 15, "enabled": True, "auto_on_game": True, "background": dict(BG), "widgets": w}, "eve", "eve_warp")


def _eve_echo():
    return _theme_player("eve", "EVE · 深空回响", "theme_eve_echo", "eve_echo")


# ------------------------------------------------------------------ 孤独摇滚主题
def _pop_card(x, y, w, h, fill, radius=28, outline=None, width=0):
    out = {"type": "panel", "x": x, "y": y, "w": w, "h": h, "fill": fill, "radius": radius}
    if outline:
        out.update(outline=outline, outline_width=width or 1)
    return out


def _bocchi_stage():
    pink, cyan, lemon, plum = "#F24E9B", "#36D9FF", "#FFE45E", "#26113BE0"
    w = [
        _pop_card(16, 16, 328, 224, pink, 34, "#FFC2DE", 2), T("LIVE // 今天也要闪耀", 38, 34, 284, 30, 19, "#FFF0F7", TITLE),
        T("{time}", 26, 66, 308, 110, 92, "#FFFFFF", NUM, "center"), T("{date}  {weekday}", 34, 184, 292, 34, 23, "#FFF0F7", NUM, "center"),
        _pop_card(360, 16, 204, 104, lemon, 28), {"type": "weather_icon", "x": 370, "y": 38, "w": 48, "h": 48, "color": "$ink", "color2": "$pink"},
        T("{weather_temp}°", 424, 27, 120, 52, 40, "#211035", NUM), T("{weather_desc} · {weather_city}", 424, 78, 132, 24, 16, "#4C2460", align="left"),
        _pop_card(580, 16, 204, 104, cyan, 28), T("CPU // 主唱", 596, 26, 170, 24, 17, "#211035", TITLE),
        T("{cpu_percent:.0f}%", 590, 48, 124, 46, 38, "#211035", NUM), T("{cpu_temp}℃", 690, 62, 82, 26, 20, "#211035", NUM, "right"),
        _pop_card(360, 136, 204, 104, pink, 28), T("GPU // 吉他", 376, 146, 170, 24, 17, "#211035", TITLE),
        T("{gpu_percent:.0f}%", 370, 168, 124, 46, 38, "#211035", NUM), T("{gpu_temp:.0f}℃", 470, 182, 82, 26, 20, "#211035", NUM, "right"),
        _pop_card(580, 136, 204, 104, plum, 28, "#36D9FFAA", 2), T("RAM // 体力值", 596, 146, 170, 24, 17, "$accent2", TITLE),
        T("{ram_percent:.0f}%", 588, 168, 92, 46, 36, "#FFF8FD", NUM), T("{ram_used} GB", 672, 166, 100, 22, 15, "#FFF8FD", NUM, "right"),
        T("总量 {ram_total} GB", 670, 190, 102, 22, 14, "#D4B4E6", NUM, "right"),
        {"type": "bar", "value": "ram_percent", "x": 596, "y": 218, "w": 172, "h": 6, "color": "$accent2", "bg": "#FFFFFF22", "radius": 3, "warn_at": 90},
        _pop_card(16, 256, 426, 208, plum, 32, "#FF5FA8AA", 2), T("LIVE LINE // 网络信号", 38, 272, 360, 28, 19, "$accent", TITLE),
        T("↓ 下载 {net_down:.2f} MB/s", 38, 304, 384, 36, 27, "$accent2", NUM), T("↑ 上传 {net_up:.2f} MB/s", 38, 344, 384, 32, 23, "#FF8FC7", NUM),
        T("延迟 {ping_ms} ms  ·  抖动 {ping_jitter_ms} ms", 38, 382, 384, 26, 18, "#FFF8FD", NUM),
        {"type": "graph", "value": "net_down", "x": 38, "y": 416, "w": 384, "h": 36, "color": "$accent2", "min": 0, "max": "auto", "thickness": 2, "fill": True},
        _pop_card(458, 256, 326, 208, lemon, 32, "#FFF3A8", 2), T("ON TOUR // 在线时长", 482, 272, 280, 30, 20, "#211035", TITLE),
        T("{uptime}", 478, 318, 286, 50, 31, "#211035", NUM), T("★ {hostname} ★  STAGE ONLINE", 480, 396, 282, 28, 18, "#7A1E6B", NUM),
    ]
    return _mark({"name": "摇滚 · 舞台中心", "duration": 18, "enabled": True, "background": dict(BG), "widgets": w}, "bocchi", "bocchi_stage")


def _bocchi_gear():
    pink, cyan, lemon, plum = "#F24E9B", "#36D9FF", "#FFE45E", "#26113BE0"
    w = [
        T("GEAR CHECK // 设备也要摇滚", 28, 20, 560, 36, 27, "#FFF8FD", TITLE), T("{time}", 632, 22, 140, 32, 26, "$accent2", NUM, "right"),
        _pop_card(20, 76, 372, 240, pink, 34, "#FFC2DE", 2), T("CPU // 主音吉他", 42, 92, 320, 30, 21, "#211035", TITLE),
        {"type": "gauge", "value": "cpu_percent", "x": 42, "y": 132, "w": 148, "h": 148, "color": "#211035", "bg": "#FFFFFF38", "label": "LOAD", "warn_at": 90, "font": NUM, "text_color": "#211035", "label_color": "#5A1A4D", "size": 26},
        T("{cpu_temp}℃", 206, 134, 166, 58, 46, "#211035", NUM), T("功耗 {cpu_power} W", 206, 198, 168, 30, 23, "#4A123F", NUM),
        T("{cpu_freq} MHz", 206, 240, 168, 30, 22, "#211035", NUM), T("{cpu_cores}", 206, 276, 168, 26, 18, "#4A123F", NUM),
        _pop_card(408, 76, 372, 240, cyan, 34, "#B5F3FF", 2), T("GPU // 节奏鼓手", 430, 92, 320, 30, 21, "#211035", TITLE),
        {"type": "gauge", "value": "gpu_percent", "x": 430, "y": 132, "w": 148, "h": 148, "color": "#FF3D91", "bg": "#21103522", "label": "LOAD", "warn_at": 90, "font": NUM, "text_color": "#211035", "label_color": "#4A123F", "size": 26},
        T("{gpu_temp:.0f}℃", 594, 134, 170, 58, 46, "#211035", NUM), T("功耗 {gpu_power} W", 594, 198, 170, 30, 23, "#4A123F", NUM),
        T("风扇 {gpu_fan:.0f}% · {gpu_clock:.0f} MHz", 594, 240, 174, 28, 16, "#211035", NUM), T("显存 {gpu_mem_used}/{gpu_mem_total} GB", 594, 274, 174, 26, 17, "#4A123F", NUM),
        _pop_card(20, 332, 372, 132, lemon, 32, "#FFF3A8", 2), T("RAM // 体力值", 42, 348, 320, 26, 19, "#211035", TITLE),
        T("{ram_percent:.0f}%", 40, 376, 150, 54, 42, "#211035", NUM), T("{ram_used} / {ram_total} GB", 190, 392, 178, 30, 24, "#4A123F", NUM, "right"),
        {"type": "graph", "value": "ram_percent", "x": 44, "y": 432, "w": 322, "h": 24, "color": "$accent", "min": 0, "max": 100, "thickness": 2, "fill": True},
        _pop_card(408, 332, 372, 132, plum, 32, "#FF5FA8AA", 2), T("NET // 演出直播", 430, 348, 320, 26, 19, "$accent2", TITLE),
        T("↓ {net_down:.2f} MB/s", 430, 378, 328, 30, 25, "#FFF8FD", NUM), T("↑ {net_up:.2f} MB/s", 430, 412, 190, 28, 21, "#FF8FC7", NUM),
        T("{ping_ms} ms", 622, 414, 140, 26, 20, "$accent2", NUM, "right"),
    ]
    return _mark({"name": "摇滚 · 设备心跳", "duration": 18, "enabled": True, "background": dict(BG), "widgets": w}, "bocchi", "bocchi_gear")


def _bocchi_live():
    return _theme_player("bocchi", "摇滚 · 音乐现场", "theme_bocchi_live", "bocchi_live")


# ------------------------------------------------------------------ EVA 主题（原创同人配色）
def _eva_bio():
    ink = "#12071F"
    w = [
        P(16, 14, 768, 50, radius=8, fill="#160A2AEC", outline="#8CFF3F", outline_width=2),
        {"type": "panel", "x": 26, "y": 22, "w": 36, "h": 34, "fill": "#FF8A3D", "radius": 3},
        {"type": "panel", "x": 28, "y": 24, "w": 32, "h": 4, "fill": ink, "radius": 0},
        {"type": "panel", "x": 28, "y": 50, "w": 32, "h": 4, "fill": ink, "radius": 0},
        T("EVA // 生物监测", 78, 22, 480, 36, 27, "#8CFF3F", TITLE), T("{time}", 594, 20, 172, 40, 32, "#FF8A3D", NUM, "right"),
        P(16, 78, 376, 188, radius=10, fill="#150B28E6", outline="#8CFF3F", outline_width=2), T("CPU // 神经同步", 30, 90, 220, 28, 19, "$accent", TITLE),
        {"type": "brand", "device": "cpu", "x": 286, "y": 90, "w": 86, "h": 24, "show_name": False, "style": "badge", "color": "$text"},
        {"type": "gauge", "value": "cpu_percent", "x": 28, "y": 128, "w": 126, "h": 126, "color": "#8CFF3F", "bg": "#8CFF3F1F", "label": "CPU", "warn_at": 90, "font": NUM},
        T("{cpu_temp}℃", 166, 126, 204, 56, 46, "$text", NUM), T("功耗 {cpu_power} W", 168, 184, 190, 30, 23, "#FF8A3D", NUM), T("{cpu_freq} MHz · {cpu_cores}", 168, 222, 204, 28, 17, "$muted", NUM),
        P(408, 78, 376, 188, radius=10, fill="#150B28E6", outline="#FF8A3D", outline_width=2), T("GPU // 视觉同步", 422, 90, 220, 28, 19, "$accent2", TITLE),
        {"type": "brand", "device": "gpu", "x": 678, "y": 90, "w": 86, "h": 24, "show_name": False, "style": "badge", "color": "$text"},
        {"type": "gauge", "value": "gpu_percent", "x": 420, "y": 128, "w": 126, "h": 126, "color": "#FF8A3D", "bg": "#FF8A3D1F", "label": "GPU", "warn_at": 90, "font": NUM},
        T("{gpu_temp:.0f}℃", 558, 126, 194, 56, 46, "$text", NUM), T("功耗 {gpu_power} W", 560, 184, 190, 30, 23, "#FF8A3D", NUM),
        T("显存 {gpu_mem_used}/{gpu_mem_total} GB", 560, 218, 208, 24, 16, "$muted", NUM), T("风扇 {gpu_fan:.0f}% · {gpu_clock:.0f} MHz", 560, 242, 208, 19, 14, "$muted", NUM),
        P(16, 280, 240, 184, radius=10, fill="#150B28E6", outline="#8CFF3F80", outline_width=1), T("MEM // 备用电源", 32, 294, 208, 26, 18, "$accent", TITLE),
        T("{ram_percent:.0f}%", 30, 326, 200, 64, 54, "#8CFF3F", NUM), T("{ram_used} / {ram_total} GB", 34, 392, 196, 28, 21, "$text", NUM),
        {"type": "graph", "value": "ram_percent", "x": 32, "y": 422, "w": 206, "h": 34, "color": "#FF8A3D", "min": 0, "max": 100, "thickness": 2, "fill": True},
        P(268, 280, 516, 184, radius=10, fill="#150B28E6", outline="#FF8A3D80", outline_width=1), T("UPLINK // 数据链路", 286, 294, 360, 26, 18, "$accent2", TITLE),
        T("↓ {net_down:.2f} MB/s", 286, 326, 252, 40, 29, "#8CFF3F", NUM), T("↑ {net_up:.2f} MB/s", 540, 328, 228, 36, 25, "#FF8A3D", NUM),
        T("延迟 {ping_ms} ms  ·  抖动 {ping_jitter_ms} ms  ·  丢包 {ping_loss}%", 286, 386, 480, 30, 19, "$text", NUM),
        {"type": "graph", "value": "net_down", "x": 286, "y": 422, "w": 480, "h": 30, "color": "#8CFF3F", "min": 0, "max": "auto", "thickness": 2, "fill": True},
    ]
    return _mark({"name": "EVA · 生物监测", "duration": 18, "enabled": True, "background": dict(BG), "widgets": w}, "eva", "eva_bio")


def _eva_sync():
    ink = "#12071F"
    w = [
        {"type": "panel", "x": 16, "y": 12, "w": 768, "h": 34, "fill": "#FF8A3D", "radius": 5, "outline": "#FFD0A8", "outline_width": 1},
        {"type": "panel", "x": 24, "y": 18, "w": 10, "h": 22, "fill": "#8CFF3F", "radius": 1},
        {"type": "panel", "x": 39, "y": 18, "w": 10, "h": 22, "fill": ink, "radius": 1},
        T("SYNCHRONIZATION // 战斗同步", 62, 18, 520, 26, 20, ink, TITLE), T("{time}", 618, 18, 148, 26, 22, ink, NUM, "right"),
        P(16, 58, 184, 284, radius=10, fill="#130824E8", outline="#8CFF3F", outline_width=2), T("CPU // 神经", 28, 70, 120, 26, 17, "$accent", TITLE),
        {"type": "brand", "device": "cpu", "x": 122, "y": 71, "w": 66, "h": 22, "show_name": False, "style": "badge", "color": "$text"},
        {"type": "gauge", "value": "cpu_percent", "x": 36, "y": 112, "w": 144, "h": 140, "color": "#8CFF3F", "bg": "#8CFF3F1C", "label": "SYNC", "warn_at": 90, "font": NUM, "size": 28},
        T("{cpu_temp}℃", 24, 258, 168, 40, 30, "$text", NUM, "center"), T("功耗 {cpu_power} W", 24, 300, 168, 26, 19, "$accent2", NUM, "center"),
        P(600, 58, 184, 284, radius=10, fill="#130824E8", outline="#FF8A3D", outline_width=2), T("GPU // 视觉", 612, 70, 120, 26, 17, "$accent2", TITLE),
        {"type": "brand", "device": "gpu", "x": 706, "y": 71, "w": 66, "h": 22, "show_name": False, "style": "badge", "color": "$text"},
        {"type": "gauge", "value": "gpu_percent", "x": 620, "y": 112, "w": 144, "h": 140, "color": "#FF8A3D", "bg": "#FF8A3D1C", "label": "SYNC", "warn_at": 90, "font": NUM, "size": 28},
        T("{gpu_temp:.0f}℃", 608, 258, 168, 40, 30, "$text", NUM, "center"), T("功耗 {gpu_power} W", 608, 300, 168, 26, 19, "$accent2", NUM, "center"),
        P(216, 58, 368, 284, radius=12, fill="#0D061BE8", outline="#8CFF3F", outline_width=2), T("SYNC RATIO // 战斗同步率", 230, 76, 340, 30, 20, "$accent2", TITLE, "center"),
        {"type": "panel", "x": 238, "y": 118, "w": 46, "h": 4, "fill": "#8CFF3F", "radius": 2}, {"type": "panel", "x": 516, "y": 118, "w": 46, "h": 4, "fill": "#FF8A3D", "radius": 2},
        T("{fps}", 226, 130, 348, 100, 88, "#8CFF3F", NUM, "center"), T("FPS", 226, 234, 348, 26, 21, "$accent2", NUM, "center"),
        T("{fps_app}", 238, 270, 324, 30, 21, "$text", NUM, "center"),
        T("{frametime} ms", 232, 310, 128, 28, 24, "$text", NUM, "center"), T("RAM {ram_percent:.0f}%", 372, 312, 176, 26, 19, "$accent", NUM, "center"),
        P(16, 354, 768, 112, radius=10, fill="#130824E8", outline="#8CFF3F80", outline_width=1), T("MEM // 战斗余量", 32, 366, 300, 24, 17, "$accent", TITLE),
        T("{ram_used} / {ram_total} GB", 32, 392, 430, 38, 28, "$text", NUM),
        {"type": "graph", "value": "ram_percent", "x": 32, "y": 430, "w": 736, "h": 26, "color": "#8CFF3F", "min": 0, "max": 100, "thickness": 2, "fill": True},
    ]
    return _mark({"name": "EVA · 同步率战斗", "duration": 15, "enabled": True, "auto_on_game": True, "background": dict(BG), "widgets": w}, "eva", "eva_sync")


# ------------------------------------------------------------------ 黑客主题
def _hacker_prompt(title, time=True):
    return [P(16, 14, 768, 50, radius=4, fill="#020A06F2", outline="#39FF1480", outline_width=1),
            T("●", 28, 26, 16, 20, 13, "#FF3B5C", NUM), T(title, 48, 23, 548, 32, 21, "$accent", TITLE),
            T("{time}", 610, 20, 156, 38, 30, "$accent2", NUM, "right") if time else P(698, 29, 12, 20, radius=1, fill="$accent", outline=None)]


def _hacker_main():
    w = _hacker_prompt("root@NIKU:~# ./monitor --live")
    w += [P(16, 78, 376, 188, radius=4, fill="#020A06E8", outline="#39FF1499", outline_width=1), T("[ CPU ]  psensor --live", 30, 90, 260, 28, 19, "$accent", TITLE),
          {"type": "brand", "device": "cpu", "x": 292, "y": 90, "w": 84, "h": 24, "show_name": False, "style": "badge", "color": "$text"},
          {"type": "gauge", "value": "cpu_percent", "x": 28, "y": 128, "w": 126, "h": 126, "color": "$accent", "bg": "#39FF1418", "label": "CPU", "warn_at": 90, "font": NUM},
          T("{cpu_temp}℃", 166, 122, 200, 46, 40, "$text", NUM), T("# power {cpu_power} W", 168, 170, 200, 28, 21, "$accent2", NUM), T("> {cpu_freq} MHz · {cpu_cores}", 168, 202, 210, 24, 15, "$muted", NUM),
          {"type": "graph", "value": "cpu_temp", "x": 168, "y": 230, "w": 208, "h": 30, "color": "$accent", "min": 25, "max": 100, "thickness": 2, "fill": True},
          P(408, 78, 376, 188, radius=4, fill="#020A06E8", outline="#36F1CD88", outline_width=1), T("[ GPU ]  telemetry --live", 422, 90, 260, 28, 19, "$accent2", TITLE),
          {"type": "brand", "device": "gpu", "x": 684, "y": 90, "w": 84, "h": 24, "show_name": False, "style": "badge", "color": "$text"},
          {"type": "gauge", "value": "gpu_percent", "x": 420, "y": 128, "w": 126, "h": 126, "color": "$accent2", "bg": "#36F1CD15", "label": "GPU", "warn_at": 90, "font": NUM},
          T("{gpu_temp:.0f}℃", 558, 122, 194, 46, 40, "$text", NUM), T("# power {gpu_power} W", 560, 170, 200, 26, 21, "$accent2", NUM),
          T("> vram {gpu_mem_used}/{gpu_mem_total} GB", 560, 198, 208, 24, 15, "$muted", NUM),
          {"type": "graph", "value": "gpu_temp", "x": 560, "y": 226, "w": 208, "h": 32, "color": "$accent2", "min": 25, "max": 100, "thickness": 2, "fill": True},
          P(16, 278, 240, 186, radius=4, fill="#020A06E8", outline="#39FF1466", outline_width=1), T("[ MEM ]  malloc --stats", 32, 292, 210, 26, 18, "$accent", TITLE),
          T("{ram_percent:.0f}%", 30, 322, 200, 68, 56, "$accent", NUM), T("used {ram_used} / {ram_total} GB", 34, 394, 200, 28, 19, "$text", NUM),
          {"type": "graph", "value": "ram_percent", "x": 32, "y": 426, "w": 206, "h": 32, "color": "$accent", "min": 0, "max": 100, "thickness": 2, "fill": True},
          P(268, 278, 516, 186, radius=4, fill="#020A06E8", outline="#36F1CD66", outline_width=1), T("[ NET ]  iftop -i eth0", 286, 292, 300, 26, 18, "$accent2", TITLE),
          T("↓ {net_down:.2f} MB/s", 286, 326, 250, 40, 29, "$accent", NUM), T("↑ {net_up:.2f} MB/s", 542, 328, 226, 36, 24, "$accent2", NUM),
          T("> rtt {ping_ms} ms  ·  jitter {ping_jitter_ms} ms  ·  loss {ping_loss}%", 286, 390, 480, 30, 18, "$text", NUM),
          {"type": "graph", "value": "net_down", "x": 286, "y": 424, "w": 480, "h": 32, "color": "$accent", "min": 0, "max": "auto", "thickness": 2, "fill": True}]
    return _mark({"name": "黑客 · 主终端", "duration": 18, "enabled": True, "background": dict(BG), "widgets": w}, "hacker", "hacker_main")


def _hacker_trace():
    w = _hacker_prompt("root@NIKU:~# tcpdump -nn -i any --live")
    w += [P(16, 78, 488, 224, radius=4, fill="#020A06EC", outline="#39FF14A0", outline_width=1), T("[ TRAFFIC ]  realtime bandwidth", 32, 92, 420, 28, 19, "$accent", TITLE),
          T("RX  {net_down:.2f} MB/s", 32, 126, 430, 52, 40, "$accent", NUM), T("TX  {net_up:.2f} MB/s", 32, 184, 430, 40, 30, "$accent2", NUM),
          {"type": "graph", "value": "net_down", "x": 34, "y": 232, "w": 452, "h": 54, "color": "$accent", "min": 0, "max": "auto", "thickness": 2, "fill": True},
          P(520, 78, 264, 224, radius=4, fill="#020A06EC", outline="#36F1CD90", outline_width=1), T("[ PROBE ]  ping 223.5.5.5", 536, 92, 240, 28, 18, "$accent2", TITLE),
          T("{ping_ms} ms", 534, 128, 230, 62, 50, "$accent", NUM, "center"), T("jitter  {ping_jitter_ms} ms", 536, 204, 232, 28, 22, "$text", NUM, "center"), T("packet loss  {ping_loss}%", 536, 238, 232, 26, 19, "$warn", NUM, "center"),
          {"type": "graph", "value": "ping_ms", "x": 536, "y": 270, "w": 232, "h": 24, "color": "$accent", "min": 0, "max": "auto", "thickness": 2, "fill": True},
          P(16, 314, 768, 152, radius=4, fill="#020A06EC", outline="#39FF1470", outline_width=1), T("[ DISK I/O ]  iostat -x 1", 32, 328, 420, 28, 19, "$accent", TITLE),
          T("read  {disk_read_kbps:.2f} MB/s", 32, 364, 336, 34, 25, "$accent", NUM), T("write {disk_write_kbps:.2f} MB/s", 390, 364, 370, 34, 25, "$accent2", NUM),
          {"type": "drives", "x": 32, "y": 404, "w": 700, "h": 52, "max": 3, "size": 16, "bar": "$accent", "muted": "$muted", "color": "$text", "warn_at": 90}]
    return _mark({"name": "黑客 · 流量追踪", "duration": 18, "enabled": True, "background": dict(BG), "widgets": w}, "hacker", "hacker_trace")


# ------------------------------------------------------------------ 七套新主题主屏
def _new_main(theme, design_id, name, widgets):
    return _mark({"name": name, "duration": 18, "enabled": True, "background": dict(BG), "widgets": widgets}, theme, design_id)


def _ink_main():
    w = [T("山 河 日 历", 34, 22, 280, 44, 31, "$text", TITLE), T("{time}", 36, 74, 470, 126, 112, "$text", TITLE),
         T("{date}  ·  {weekday}", 42, 204, 380, 36, 24, "$accent"), P(602, 24, 78, 78, radius=8, fill="$accent", outline=None), T("山", 602, 37, 78, 52, 40, "#FFF8EC", TITLE, "center"),
         P(24, 264, 360, 164, radius=16, fill="$panel", outline="#2D4A4340", outline_width=1), T("松风 · 处理器", 44, 278, 220, 28, 20, "$accent2", TITLE), T("{cpu_percent:.0f}%", 42, 310, 150, 58, 46, "$text", NUM), T("{cpu_temp}℃", 196, 322, 160, 38, 28, "$accent", NUM), T("{cpu_freq} MHz · {cpu_cores}", 46, 372, 320, 24, 16, "$muted", NUM),
         {"type": "graph", "value": "cpu_percent", "x": 44, "y": 398, "w": 320, "h": 24, "color": "$accent", "min": 0, "max": 100, "thickness": 2, "fill": True},
         P(408, 264, 368, 164, radius=16, fill="$panel", outline="#2D4A4340", outline_width=1), T("流云 · 显卡", 428, 278, 220, 28, 20, "$accent2", TITLE), T("{gpu_percent:.0f}%", 426, 310, 150, 58, 46, "$text", NUM), T("{gpu_temp:.0f}℃", 580, 322, 160, 38, 28, "$accent", NUM), T("显存 {gpu_mem_used}/{gpu_mem_total} GB · 风扇 {gpu_fan:.0f}%", 430, 372, 328, 24, 15, "$muted", NUM),
         {"type": "graph", "value": "gpu_percent", "x": 428, "y": 398, "w": 328, "h": 24, "color": "$accent", "min": 0, "max": 100, "thickness": 2, "fill": True},
         P(24, 438, 744, 30, radius=15, fill="$panel", outline="#2D4A4333", outline_width=1), T("雨落  ↓ {net_down:.2f} MB/s    ↑ {net_up:.2f} MB/s", 44, 441, 450, 24, 18, "$accent2", NUM), T("内存 {ram_percent:.0f}%", 616, 441, 134, 24, 18, "$accent", NUM, "right")]
    return _new_main("ink", "ink_main", "水墨 · 山河日历", w)


def _tron_main():
    w = [P(16, 14, 768, 50, radius=4, fill="#03101BE8", outline="#00E5FF99", outline_width=1), T("TRON // GRID STATUS", 32, 24, 430, 30, 23, "$accent", NUM), T("{time}", 612, 20, 154, 38, 31, "$accent2", NUM, "right"),
         P(16, 78, 376, 188, radius=5, fill="#03101BE6", outline="#00E5FFAA", outline_width=2), T("IDENTITY DISC // CPU", 32, 92, 320, 28, 19, "$accent", NUM), {"type": "gauge", "value": "cpu_percent", "x": 28, "y": 128, "w": 126, "h": 126, "color": "#00E5FF", "bg": "#00E5FF18", "label": "CLU", "warn_at": 90, "font": NUM}, T("{cpu_temp}℃", 166, 124, 200, 46, 40, "$text", NUM), T("{cpu_freq} MHz", 168, 172, 200, 28, 22, "$accent2", NUM), T("{cpu_cores}", 168, 202, 190, 24, 16, "$muted", NUM),
         {"type": "graph", "value": "cpu_temp", "x": 168, "y": 228, "w": 200, "h": 30, "color": "#00E5FF", "min": 25, "max": 100, "thickness": 2, "fill": True},
         P(408, 78, 376, 188, radius=5, fill="#03101BE6", outline="#FF8A00AA", outline_width=2), T("LIGHT CYCLE // GPU", 424, 92, 330, 28, 19, "$accent2", NUM), {"type": "gauge", "value": "gpu_percent", "x": 420, "y": 128, "w": 126, "h": 126, "color": "#FF8A00", "bg": "#FF8A0018", "label": "GPU", "warn_at": 90, "font": NUM}, T("{gpu_temp:.0f}℃", 558, 124, 190, 46, 40, "$text", NUM), T("{gpu_power} W", 560, 172, 200, 28, 22, "$accent2", NUM), T("VRAM {gpu_mem_used}/{gpu_mem_total} GB", 560, 202, 200, 24, 15, "$muted", NUM),
         {"type": "graph", "value": "gpu_temp", "x": 560, "y": 228, "w": 200, "h": 30, "color": "#FF8A00", "min": 25, "max": 100, "thickness": 2, "fill": True},
         P(16, 278, 768, 184, radius=5, fill="#03101BE6", outline="#00E5FF66", outline_width=1), T("USER // MEMORY", 32, 292, 240, 26, 18, "$accent", NUM), T("{ram_percent:.0f}%", 30, 324, 190, 68, 56, "$accent", NUM), T("{ram_used} / {ram_total} GB", 232, 344, 230, 34, 25, "$text", NUM), T("↓ {net_down:.2f} MB/s   ↑ {net_up:.2f} MB/s", 464, 342, 300, 34, 22, "$accent2", NUM, "right"), {"type": "bar", "value": "ram_percent", "x": 32, "y": 418, "w": 736, "h": 10, "color": "#00E5FF", "bg": "#00E5FF1C", "radius": 1, "warn_at": 90}, T("PING {ping_ms} ms  ·  UPTIME {uptime}", 32, 436, 736, 22, 15, "$muted", NUM)]
    return _new_main("tron", "tron_main", "TRON · 光轮主控", w)


def _persona_main():
    red, white = "#E60012", "#FFF7F3"
    w = [P(16, 16, 326, 224, fill=red, radius=0), T("TAKE YOUR HEART", 34, 30, 290, 24, 16, "#FFFFFF", NUM), T("{time}", 26, 62, 306, 108, 92, white, NUM, "center"), T("{date}  {weekday}", 32, 180, 294, 32, 22, white, NUM, "center"),
         P(352, 16, 208, 224, fill="#111012", radius=0, outline="#FFFFFF55", outline_width=2), T("CPU", 368, 26, 160, 30, 21, red, NUM), T("{cpu_percent:.0f}%", 362, 62, 188, 56, 48, white, NUM, "center"), T("{cpu_temp}℃", 366, 124, 180, 32, 27, red, NUM, "center"), T("{cpu_freq} MHz", 366, 160, 180, 24, 17, "$muted", NUM, "center"),
         {"type": "graph", "value": "cpu_percent", "x": 366, "y": 192, "w": 180, "h": 28, "color": red, "min": 0, "max": 100, "thickness": 2, "fill": True},
         P(572, 16, 212, 224, fill="#F5F1E8", radius=0), T("GPU", 588, 26, 170, 30, 21, red, NUM), T("{gpu_percent:.0f}%", 582, 62, 192, 56, 48, "#111012", NUM, "center"), T("{gpu_temp:.0f}℃", 586, 124, 184, 32, 27, "#111012", NUM, "center"), T("{gpu_power} W", 586, 160, 184, 24, 17, "#7A1D23", NUM, "center"),
         {"type": "graph", "value": "gpu_percent", "x": 586, "y": 192, "w": 184, "h": 28, "color": red, "min": 0, "max": 100, "thickness": 2, "fill": True},
         P(16, 252, 384, 208, fill="#111012", radius=0, outline=red, outline_width=3), T("MEMORY // 记忆宫殿", 34, 266, 330, 28, 20, red, NUM), T("{ram_percent:.0f}%", 32, 304, 180, 70, 58, white, NUM), T("{ram_used} / {ram_total} GB", 208, 324, 170, 34, 25, white, NUM, "right"),
         {"type": "graph", "value": "ram_percent", "x": 34, "y": 392, "w": 344, "h": 26, "color": red, "min": 0, "max": 100, "thickness": 2, "fill": True}, T("PING {ping_ms} ms  ·  ↑ {net_up:.2f} MB/s", 34, 426, 340, 24, 17, "$muted", NUM),
         P(410, 252, 374, 208, fill=red, radius=0), T("TAKE THE NET // 网络", 428, 266, 330, 28, 20, white, NUM), T("↓ {net_down:.2f} MB/s", 428, 302, 336, 46, 36, white, NUM), T("延迟 {ping_ms} ms · 抖动 {ping_jitter_ms} ms", 428, 350, 336, 28, 19, white, NUM), T("丢包 {ping_loss}%  ·  {hostname}", 428, 382, 336, 26, 17, "#FFD9D9", NUM),
         {"type": "graph", "value": "net_down", "x": 428, "y": 414, "w": 336, "h": 34, "color": white, "min": 0, "max": "auto", "thickness": 2, "fill": True}]
    return _new_main("persona", "persona_main", "怪盗 · 系统预告信", w)


def _lab_main():
    amber, green = "#FFB347", "#7CFF8A"
    w = [P(16, 14, 768, 50, radius=3, fill="#1B120AE8", outline="#FFB34788", outline_width=1), T("FG////LAB  //  实验记录 01.048596", 30, 23, 540, 32, 22, amber, NUM), T("{time}", 612, 20, 156, 38, 31, green, NUM, "right"),
         P(16, 78, 376, 188, radius=4, fill="#1B120AE6", outline="#FFB34799", outline_width=1), T("DIVERGENCE // CPU", 32, 92, 320, 28, 19, amber, NUM), T("{cpu_percent:.0f}%", 30, 128, 168, 66, 54, green, NUM), T("{cpu_temp}℃", 190, 128, 184, 60, 48, "$text", NUM), T("PWR {cpu_power} W", 190, 190, 180, 30, 22, amber, NUM), T("{cpu_freq} MHz · {cpu_cores}", 190, 228, 190, 26, 16, "$muted", NUM), {"type": "graph", "value": "cpu_percent", "x": 32, "y": 200, "w": 138, "h": 46, "color": green, "min": 0, "max": 100, "thickness": 2, "fill": True},
         P(408, 78, 376, 188, radius=4, fill="#1B120AE6", outline="#7CFF8A77", outline_width=1), T("READING // GPU", 424, 92, 330, 28, 19, green, NUM), T("{gpu_percent:.0f}%", 422, 128, 168, 66, 54, amber, NUM), T("{gpu_temp:.0f}℃", 582, 128, 184, 60, 48, "$text", NUM), T("PWR {gpu_power} W", 582, 190, 180, 30, 22, green, NUM), T("VRAM {gpu_mem_used}/{gpu_mem_total} GB", 582, 228, 184, 26, 16, "$muted", NUM), {"type": "graph", "value": "gpu_percent", "x": 424, "y": 200, "w": 138, "h": 46, "color": amber, "min": 0, "max": 100, "thickness": 2, "fill": True},
         P(16, 278, 768, 184, radius=4, fill="#1B120AE6", outline="#FFB34777", outline_width=1), T("MEM // 记忆容量", 32, 292, 300, 26, 18, amber, NUM), T("{ram_percent:.0f}%", 30, 324, 190, 68, 56, green, NUM), T("used {ram_used} / {ram_total} GB", 226, 344, 236, 34, 24, "$text", NUM), T("↓ {net_down:.2f} MB/s   ↑ {net_up:.2f} MB/s", 474, 346, 290, 30, 20, amber, NUM, "right"), {"type": "graph", "value": "ram_percent", "x": 32, "y": 404, "w": 736, "h": 26, "color": amber, "min": 0, "max": 100, "thickness": 2, "fill": True}, T("RTT {ping_ms} ms · JITTER {ping_jitter_ms} ms · LOSS {ping_loss}% · {hostname}", 32, 434, 736, 22, 15, "$muted", NUM)]
    return _new_main("lab", "lab_main", "实验室 · 时间机器", w)


def _nothing_main():
    red, white = "#FF3B30", "#FAFAFA"
    w = [T("NOTHING  //  SYSTEM", 26, 20, 480, 30, 20, white, NUM), T("{time}", 24, 58, 470, 112, 96, white, NUM), P(736, 92, 14, 14, radius=7, fill=red, outline=None), T("● LIVE", 606, 86, 112, 28, 18, red, NUM, "right"),
         P(16, 202, 376, 198, radius=20, fill="#0B0B0BE8", outline="#FFFFFF22", outline_width=1), T("01 // CPU", 34, 220, 220, 28, 18, "$muted", NUM), T("{cpu_percent:.0f}%", 30, 258, 192, 76, 64, white, NUM), T("{cpu_temp}℃", 220, 268, 150, 44, 34, red, NUM), {"type": "graph", "value": "cpu_percent", "x": 34, "y": 346, "w": 336, "h": 24, "color": white, "min": 0, "max": 100, "thickness": 2, "fill": True}, T("dot {cpu_freq} MHz  ·  {cpu_cores}", 34, 372, 330, 24, 15, "$muted", NUM),
         P(408, 202, 376, 198, radius=20, fill="#0B0B0BE8", outline="#FFFFFF22", outline_width=1), T("02 // GPU", 426, 220, 220, 28, 18, "$muted", NUM), T("{gpu_percent:.0f}%", 422, 258, 192, 76, 64, white, NUM), T("{gpu_temp:.0f}℃", 612, 268, 150, 44, 34, red, NUM), {"type": "graph", "value": "gpu_percent", "x": 426, "y": 346, "w": 336, "h": 24, "color": white, "min": 0, "max": 100, "thickness": 2, "fill": True}, T("VRAM {gpu_mem_used}/{gpu_mem_total} GB", 426, 372, 330, 24, 15, "$muted", NUM),
         P(16, 416, 768, 48, radius=24, fill="#0B0B0BE8", outline="#FFFFFF20", outline_width=1), T("RAM {ram_percent:.0f}%", 38, 427, 170, 28, 20, white, NUM), T("↓ {net_down:.2f} MB/s", 232, 427, 220, 28, 20, white, NUM), T("↑ {net_up:.2f} MB/s", 448, 427, 190, 28, 20, "$muted", NUM), T("{ping_ms} ms", 642, 427, 116, 28, 20, red, NUM, "right")]
    return _new_main("nothing", "nothing_main", "Nothing · 点阵系统", w)


def _mac_main():
    ink, blue = "#1D1D1B", "#2F65A7"
    w = [P(10, 10, 780, 32, radius=0, fill="#F8F4E9F5", outline=ink, outline_width=2), T("●  文件   编辑   显示   特殊", 24, 17, 420, 22, 15, ink, NUM), T("{time}   {date}", 526, 17, 248, 22, 15, ink, NUM, "right"),
         P(24, 64, 360, 188, radius=0, fill="#F8F4E9F2", outline=ink, outline_width=2), P(26, 66, 356, 30, radius=0, fill=blue, outline=None), T("系统状态", 40, 72, 180, 22, 16, "#FFFFFF", NUM), T("处理器", 42, 112, 180, 26, 18, ink, NUM), T("{cpu_percent:.0f}%", 38, 144, 160, 58, 48, ink, NUM), T("{cpu_temp}℃", 204, 146, 150, 44, 34, blue, NUM), T("{cpu_freq} MHz", 204, 194, 150, 22, 16, "$muted", NUM),
         {"type": "graph", "value": "cpu_percent", "x": 38, "y": 220, "w": 328, "h": 26, "color": blue, "min": 0, "max": 100, "thickness": 2, "fill": True},
         P(416, 64, 360, 188, radius=0, fill="#F8F4E9F2", outline=ink, outline_width=2), P(418, 66, 356, 30, radius=0, fill=blue, outline=None), T("显卡信息", 432, 72, 180, 22, 16, "#FFFFFF", NUM), T("显卡", 434, 112, 180, 26, 18, ink, NUM), T("{gpu_percent:.0f}%", 430, 144, 160, 58, 48, ink, NUM), T("{gpu_temp:.0f}℃", 596, 146, 150, 44, 34, blue, NUM), T("显存 {gpu_mem_used}/{gpu_mem_total} GB", 596, 194, 160, 22, 15, "$muted", NUM),
         {"type": "graph", "value": "gpu_percent", "x": 430, "y": 220, "w": 328, "h": 26, "color": blue, "min": 0, "max": 100, "thickness": 2, "fill": True},
         P(24, 276, 752, 186, radius=0, fill="#F8F4E9F2", outline=ink, outline_width=2), P(26, 278, 748, 30, radius=0, fill=ink, outline=None), T("内存与网络", 40, 284, 220, 22, 16, "#F8F4E9", NUM), T("内存", 44, 326, 160, 26, 18, ink, NUM), T("{ram_percent:.0f}%", 36, 360, 190, 62, 52, ink, NUM), T("{ram_used} / {ram_total} GB", 230, 378, 230, 34, 25, blue, NUM), T("下载 {net_down:.2f} MB/s", 492, 332, 250, 32, 23, ink, NUM), T("上传 {net_up:.2f} MB/s", 492, 374, 250, 30, 21, blue, NUM), T("延迟 {ping_ms} ms", 492, 414, 250, 28, 19, ink, NUM), {"type": "graph", "value": "ram_percent", "x": 44, "y": 414, "w": 400, "h": 34, "color": blue, "min": 0, "max": 100, "thickness": 2, "fill": True}]
    return _new_main("mac", "mac_main", "麦金塔 · 经典桌面", w)


def _tactical_main():
    orange, blue = "#F5A623", "#5AA9E6"
    w = [P(16, 14, 768, 50, radius=4, fill="#111923EB", outline=orange, outline_width=2), {"type": "panel", "x": 26, "y": 24, "w": 8, "h": 30, "fill": orange, "radius": 1}, {"type": "panel", "x": 38, "y": 24, "w": 8, "h": 30, "fill": blue, "radius": 1}, T("TACTICAL // 战术终端 · ALPHA", 62, 24, 540, 32, 23, "$text", TITLE), T("{time}", 614, 22, 152, 34, 27, orange, NUM, "right"),
         P(16, 78, 376, 188, radius=5, fill="#111923E8", outline=blue, outline_width=2), T("OPERATOR // CPU", 32, 92, 330, 28, 19, blue, TITLE), {"type": "gauge", "value": "cpu_percent", "x": 28, "y": 128, "w": 126, "h": 126, "color": orange, "bg": "#F5A6231C", "label": "CPU", "warn_at": 90, "font": NUM}, T("{cpu_temp}℃", 166, 122, 190, 46, 40, "$text", NUM), T("PWR {cpu_power} W", 168, 170, 190, 28, 21, blue, NUM), T("{cpu_freq} MHz · {cpu_cores}", 168, 202, 200, 24, 15, "$muted", NUM),
         {"type": "graph", "value": "cpu_temp", "x": 168, "y": 230, "w": 208, "h": 30, "color": orange, "min": 25, "max": 100, "thickness": 2, "fill": True},
         P(408, 78, 376, 188, radius=5, fill="#111923E8", outline=orange, outline_width=2), T("FIRE CONTROL // GPU", 424, 92, 330, 28, 19, orange, TITLE), {"type": "gauge", "value": "gpu_percent", "x": 420, "y": 128, "w": 126, "h": 126, "color": blue, "bg": "#5AA9E61C", "label": "GPU", "warn_at": 90, "font": NUM}, T("{gpu_temp:.0f}℃", 558, 122, 190, 46, 40, "$text", NUM), T("PWR {gpu_power} W", 560, 170, 190, 28, 21, orange, NUM), T("VRAM {gpu_mem_used}/{gpu_mem_total} GB", 560, 202, 200, 24, 15, "$muted", NUM),
         {"type": "graph", "value": "gpu_temp", "x": 560, "y": 230, "w": 208, "h": 30, "color": blue, "min": 25, "max": 100, "thickness": 2, "fill": True},
         P(16, 278, 768, 184, radius=5, fill="#111923E8", outline="#8E9CAB66", outline_width=1), T("SQUAD STATUS // 小队状态", 32, 292, 360, 26, 18, blue, TITLE), T("RAM {ram_percent:.0f}%", 32, 326, 226, 56, 36, "$text", NUM), T("{ram_used} / {ram_total} GB", 270, 342, 190, 32, 22, orange, NUM), T("↓ {net_down:.2f}  ↑ {net_up:.2f} MB/s", 484, 342, 284, 32, 20, "$text", NUM, "right"), {"type": "graph", "value": "ram_percent", "x": 32, "y": 398, "w": 736, "h": 28, "color": orange, "min": 0, "max": 100, "thickness": 2, "fill": True}, T("RTT {ping_ms} ms  ·  JITTER {ping_jitter_ms} ms  ·  LOSS {ping_loss}%  ·  {hostname}", 32, 432, 736, 24, 16, "$muted", NUM)]
    return _new_main("tactical", "tactical_main", "战术小队 · 行动终端", w)


def _sunset_music():
    return _theme_player("sunset", "晚风电台", "theme_sunset_music", "sunset_music")


def _gundam_music():
    return _theme_player("gundam", "机甲音轨", "theme_gundam_music", "gundam_music")


DESIGNS = {
    "apple": [("brief", "苹果 · 运行简报"), ("music_stage", "苹果 · 音乐舞台"), ("game", "苹果 · 游戏战局")],
}
_THEME_BUILDERS = {
    "apple": lambda: _apple() + [_adopt("hardware", "apple", "苹果 · 硬件仪表台"), _adopt("network", "apple", "苹果 · 网络中心"), _adopt("weather_life", "apple", "苹果 · 天气生活")],
    "minimal": lambda: [_minimal_time(), _minimal_status(), _minimal_media(), _adopt("hardware", "minimal", "简约 · 硬件仪表台"), _adopt("network", "minimal", "简约 · 网络中心"), _adopt("game", "minimal", "简约 · 游戏")],
    "geek": lambda: [_geek_host(), _geek_net(), _geek_game(), _geek_audio(), _adopt("dashboard", "geek", "极客 · 完整面板"), _adopt("hardware", "geek", "极客 · 深度仪表"), _adopt("weather_life", "geek", "极客 · 天气终端")],
    "neon": lambda: [_neon_pulse(), _neon_game(), _adopt("music_stage", "neon", "霓虹 · 音乐舞台"), _adopt("hardware", "neon", "霓虹 · 硬件仪表"), _adopt("network", "neon", "霓虹 · 网络矩阵"), _adopt("weather_life", "neon", "霓虹 · 天气电台")],
    "forest": lambda: [_forest_day(), _forest_vitals(), _adopt("music_stage", "forest", "森系 · 音乐"), _adopt("game", "forest", "森系 · 游戏战局"), _adopt("hardware", "forest", "森系 · 硬件仪表"), _adopt("network", "forest", "森系 · 网络中心"), _adopt("weather_life", "forest", "森系 · 天气生活")],
    "sunset": lambda: [_sunset_evening(), _sunset_game(), _sunset_weather(), _sunset_music(), _adopt("hardware", "sunset", "日落 · 硬件仪表"), _adopt("network", "sunset", "日落 · 网络中心"), _adopt("dashboard", "sunset", "日落 · 完整面板")],
    "gundam": lambda: [_gundam_armor(), _gundam_battle(), _gundam_maintenance(), _gundam_music(), _adopt("hardware", "gundam", "高达 · 全装甲仪表"), _adopt("network", "gundam", "高达 · 数据链路"), _adopt("weather_life", "gundam", "高达 · 气象雷达")],
    "eve": lambda: [_eve_bridge(), _eve_warp(), _eve_echo(), _adopt("hardware", "eve", "EVE · 星舰仪表"), _adopt("network", "eve", "EVE · 量子网络"), _adopt("weather_life", "eve", "EVE · 行星气象")],
    "bocchi": lambda: [_bocchi_stage(), _bocchi_gear(), _bocchi_live(), _adopt("game", "bocchi", "摇滚 · 安可游戏"), _adopt("hardware", "bocchi", "摇滚 · 综合仪表台"), _adopt("network", "bocchi", "摇滚 · 巡演链路"), _adopt("weather_life", "bocchi", "摇滚 · 天气舞台")],
    "eva": lambda: [_eva_bio(), _eva_sync(), _adopt("hardware", "eva", "EVA · 机体仪表台"), _adopt("network", "eva", "EVA · 数据链路"), _adopt("weather_life", "eva", "EVA · 外界气象"), _adopt("music_stage", "eva", "EVA · 声波同调")],
    "hacker": lambda: [_hacker_main(), _hacker_trace(), _adopt("game", "hacker", "黑客 · 帧率注入", auto=True), _adopt("hardware", "hacker", "黑客 · 硬件终端"), _adopt("network", "hacker", "黑客 · 网络终端"), _adopt("weather_life", "hacker", "黑客 · 环境监听"), _adopt("music_stage", "hacker", "黑客 · 声波监听")],
    "ink": lambda: [_ink_main(), _adopt("weather_life", "ink", "水墨 · 阴晴圆缺"), _adopt("hardware", "ink", "水墨 · 硬件卷轴"), _adopt("network", "ink", "水墨 · 云水网络"), _adopt("game", "ink", "水墨 · 行云游戏", auto=True), _adopt("music_stage", "ink", "水墨 · 山水清音")],
    "tron": lambda: [_tron_main(), _adopt("game", "tron", "TRON · 光轮竞速", auto=True), _adopt("hardware", "tron", "TRON · 核心识别"), _adopt("network", "tron", "TRON · 数据光流"), _adopt("weather_life", "tron", "TRON · 环境模拟"), _adopt("music_stage", "tron", "TRON · 脉冲音轨")],
    "persona": lambda: [_persona_main(), _adopt("game", "persona", "怪盗 · 预告信战斗", auto=True), _adopt("hardware", "persona", "怪盗 · 装备档案"), _adopt("network", "persona", "怪盗 · 潜入路线"), _adopt("weather_life", "persona", "怪盗 · 天气预告"), _adopt("music_stage", "persona", "怪盗 · 心之旋律")],
    "lab": lambda: [_lab_main(), _adopt("game", "lab", "实验室 · 时间跳跃", auto=True), _adopt("hardware", "lab", "实验室 · 仪器面板"), _adopt("network", "lab", "实验室 · 世界线网络"), _adopt("weather_life", "lab", "实验室 · 气象观测"), _adopt("music_stage", "lab", "实验室 · 声波记录")],
    "nothing": lambda: [_nothing_main(), _adopt("game", "nothing", "Nothing · 帧率点阵", auto=True), _adopt("hardware", "nothing", "Nothing · 核心遥测"), _adopt("network", "nothing", "Nothing · 网络脉冲"), _adopt("weather_life", "nothing", "Nothing · 环境读数"), _adopt("music_stage", "nothing", "Nothing · 声波点阵")],
    "mac": lambda: [_mac_main(), _adopt("game", "mac", "麦金塔 · 游戏窗口", auto=True), _adopt("hardware", "mac", "麦金塔 · 系统信息"), _adopt("network", "mac", "麦金塔 · 网络控制面板"), _adopt("weather_life", "mac", "麦金塔 · 天气窗口"), _adopt("music_stage", "mac", "麦金塔 · 音乐播放器")],
    "tactical": lambda: [_tactical_main(), _adopt("game", "tactical", "战术小队 · 交战 HUD", auto=True), _adopt("hardware", "tactical", "战术小队 · 装备遥测"), _adopt("network", "tactical", "战术小队 · 通讯链路"), _adopt("weather_life", "tactical", "战术小队 · 战场气象"), _adopt("music_stage", "tactical", "战术小队 · 战地电台")],
}


def build_theme(theme_id):
    screens = copy.deepcopy(_THEME_BUILDERS[theme_id]())
    for screen in screens:
        instrument_design.normalize_slow_wide_graphs(screen.get("widgets"))
    return screens


@lru_cache(maxsize=1)
def _catalog_cached():
    out = []
    for key, meta in PRESET_THEMES.items():
        screens = build_theme(key)
        out.append({"id": key, "name": meta["name"], "skin": meta["skin"], "description": meta["description"],
                    "screens": [s["name"] for s in screens]})
    return tuple(out)


def catalog():
    """内置主题目录是只读常量：只构建一次，接口每次返回独立副本避免被自定义主题污染。"""
    return [copy.deepcopy(item) for item in _catalog_cached()]
