"""主题化整点报时覆盖屏。

整点前 5 秒临时接管副屏，不改变轮播索引；背景、配色、字体和动态矢量
均取自当前主题。布局只负责信息层级，具体颜色由 renderer 解析主题变量。
"""
import copy

CHIME_SECONDS = 5

_STYLES = {
    "apple": ("APPLE TIME", "整点已到 · 片刻留白", "orbit", 34, 1),
    "minimal": ("MINIMAL HOUR", "整点 · 刚刚好", "orbit", 2, 1),
    "geek": ("SYSTEM CLOCK // SYNC", "整点同步完成", "chip", 5, 2),
    "neon": ("NEON HOUR // 00", "霓虹整点时刻", "light_disc", 22, 2),
    "forest": ("FOREST BELL", "林间整点 · 歇一息", "ink_bamboo", 30, 1),
    "sunset": ("GOLDEN HOUR", "暮色整点 · 晚风有信", "orbit", 26, 2),
    "gundam": ("MISSION TIME // 00:00", "整点校准 · 全装甲待命", "gpu_card", 0, 2),
    "eve": ("BRIDGE TIME SIGNAL", "舰桥授时 · 星图对齐", "orbit", 28, 1),
    "bocchi": ("LIVE ON THE HOUR", "整点开演 · 舞台就绪", "star_burst", 30, 2),
    "eva": ("SYNC RATE 100%", "整点同步 · 状态稳定", "dot_glyph", 2, 2),
    "hacker": ("root@hourly:~# chime", "CRON FIRED · 整点任务", "radar", 0, 1),
    "ink": ("山水授时", "时辰已至 · 整点", "ink_bamboo", 18, 1),
    "tron": ("GRID TIME // SYNC", "光轮授时 · 整点对齐", "light_disc", 4, 2),
    "persona": ("TAKE YOUR TIME", "整点预告信已送达", "star_burst", 4, 2),
    "lab": ("DIVERGENCE 00:00", "世界线整点记录", "gears", 8, 1),
    "nothing": ("HOUR PULSE", "整点脉冲 · 点阵归零", "dot_glyph", 40, 1),
    "mac": ("Macintosh Time", "整点报时 · 桌面时钟", "pixel_computer", 3, 1),
    "tactical": ("T-MINUS 00:00", "整点到位 · 全员校准", "radar", 4, 2),
}


def is_chime_time(local_time, seconds=CHIME_SECONDS):
    try:
        duration = max(1, min(60, int(seconds)))
    except (TypeError, ValueError):
        duration = CHIME_SECONDS
    return local_time.tm_min == 0 and 0 <= local_time.tm_sec < duration


def _text(text, x, y, w, h, size, color="$text", font="$font_num", align="center", **extra):
    widget = {"type": "text", "text": text, "x": x, "y": y, "w": w, "h": h, "size": size,
              "color": color, "font": font, "align": align}
    widget.update(extra)
    return widget


def _panel(x, y, w, h, radius, fill="$panel", outline="$accent", width=1, **extra):
    widget = {"type": "panel", "x": x, "y": y, "w": w, "h": h, "radius": radius,
              "fill": fill, "outline": outline, "outline_width": width}
    widget.update(extra)
    return widget


def build(theme_id, theme_name, skin_name, skin, background, bg_decor=None, portrait=False):
    """生成当前主题的整点屏。静态文本中的 {time} 每帧由渲染器解析。"""
    style = _STYLES.get(theme_id, ("HOURLY CHIME", "整点报时", "orbit", 24, 1))
    eyebrow, message, vector_style, radius, outline_width = style
    skin = skin or {}
    accent = skin.get("accent", "#64d2ff")
    accent2 = skin.get("accent2", "#bf5af2")
    title = "$font_title"
    num = "$font_num"

    if portrait:
        widgets = [
            _panel(16, 36, 448, 728, max(3, radius), skin.get("panel", "#101522cc"), accent, outline_width),
            {"type": "vector", "style": vector_style, "x": 170, "y": 76, "w": 140, "h": 140,
             "color": accent, "color2": accent2, "speed": 1.0},
            _text(eyebrow, 32, 236, 416, 34, 18, "$accent", num),
            _text("{time}", 20, 288, 440, 168, 124, "$text", title, fit=True),
            _panel(96, 472, 288, 3, 1, accent, accent, 0),
            _text(message, 34, 502, 412, 78, 28, "$text", title, fit=True),
            _text("{date}  ·  {weekday}", 34, 602, 412, 38, 20, "$muted", num),
            _text(theme_name + " · 整点报时", 34, 704, 412, 30, 16, "$accent2", num),
        ]
    else:
        widgets = [
            _panel(18, 18, 764, 444, radius, skin.get("panel", "#101522cc"), accent, outline_width),
            _text(eyebrow, 70, 52, 600, 32, 19, "$accent", num),
            {"type": "vector", "style": vector_style, "x": 650, "y": 54, "w": 106, "h": 106,
             "color": accent, "color2": accent2, "speed": 1.0},
            _text("{time}", 50, 112, 700, 222, 184, "$text", title, fit=True),
            _panel(148, 348, 504, 3, 1, accent, accent, 0),
            _text(message, 80, 370, 640, 46, 28, "$text", title, fit=True),
            _text("{date}  ·  {weekday}", 90, 420, 620, 30, 18, "$muted", num),
            _text(theme_name + " · 整点报时", 90, 28, 620, 26, 15, "$accent2", num),
        ]
    return {"name": "整点报时", "theme_role": "hourly_chime", "hourly_chime": True,
            "skin": skin_name, "background": copy.deepcopy(background),
            "bg_decor": copy.deepcopy(bg_decor or []), "widgets": widgets}
