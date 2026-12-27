"""Skins prontas e telas prontas (paisagem 800x480).

Skin = cores + fontes + decoração de fundo. Trocar a skin muda o visual de todas as telas
que a usam, sem mexer no layout. As decorações são desenhadas em código (decor.py): nenhuma
arte, personagem ou logo de franquia é incluído.

Nas telas, use "$font_title" e "$font_num" como fonte para seguir a skin.
"""
import copy


def T(text, x, y, w, h, size=24, color="$text", font="msyh.ttc", align="left", **kw):
    return {"type": "text", "text": text, "x": x, "y": y, "w": w, "h": h, "size": size, "color": color,
            "font": font, "align": align, **kw}


def P(x, y, w, h, **kw):
    out = {"type": "panel", "x": x, "y": y, "w": w, "h": h, "fill": "$panel", "radius": 16}
    out.update(kw)
    return out


def rule(x, y, w, color="$accent", h=3):
    """Small accent rule used to give cards the same visual rhythm."""
    return {"type": "panel", "x": x, "y": y, "w": w, "h": h, "fill": color, "radius": max(1, h // 2)}


def D(style, x, y, w, h, color, color2=None, **kw):
    return {"type": "deco", "style": style, "x": x, "y": y, "w": w, "h": h, "color": color,
            "color2": color2 or color, **kw}


BG = {"type": "gradient", "color1": "$bg1", "color2": "$bg2", "direction": "diagonal"}
TITLE, NUM = "$font_title", "$font_num"


# ---------------------------------------------------------------- telas prontas

def dashboard(name="完整面板"):
    """Relógio, tempo, CPU/GPU com fabricante, RAM e HDs; FPS fica somente nas telas de jogo."""
    w = [
        T("{time}", 24, 8, 320, 70, 60, font=TITLE),
        T("{month}{day}日 {weekday}", 28, 74, 330, 26, 18, "$muted"),
        {"type": "weather_icon", "x": 600, "y": 12, "w": 64, "h": 60, "color": "$text", "color2": "$accent"},
        T("{weather_temp}°", 664, 10, 116, 64, 44, font=NUM, align="right"),
        T("{weather_city} · {weather_desc}", 380, 74, 400, 26, 16, "$muted", align="right"),
        # CPU
        P(16, 106, 376, 192),
        {"type": "brand", "device": "cpu", "x": 30, "y": 116, "w": 350, "h": 30, "color": "$text"},
        {"type": "gauge", "value": "cpu_percent", "x": 26, "y": 154, "w": 136, "h": 136, "color": "$accent",
         "bg": "#ffffff1a", "label": "CPU", "warn_at": 90, "font": NUM},
        T("{cpu_temp}°C", 172, 158, 206, 40, 32, font=NUM),
        T("{cpu_freq} MHz · {cpu_cores}", 172, 198, 206, 24, 15, "$muted"),
        # 仪表盘已经呈现实时占用率，曲线改为同一颗处理器的温度趋势，避免同值重复。
        {"type": "graph", "value": "cpu_temp", "x": 172, "y": 230, "w": 206, "h": 56, "color": "$accent",
         "min": 25, "max": 100, "fill": True},
        # GPU
        P(408, 106, 376, 192),
        {"type": "brand", "device": "gpu", "x": 422, "y": 116, "w": 350, "h": 30, "color": "$text"},
        {"type": "gauge", "value": "gpu_percent", "x": 418, "y": 154, "w": 136, "h": 136, "color": "$accent2",
         "bg": "#ffffff1a", "label": "GPU", "warn_at": 90, "font": NUM},
        T("{gpu_temp:.0f}°C", 564, 158, 206, 40, 32, font=NUM),
        T("{gpu_power} W · VRAM {gpu_mem_used}/{gpu_mem_total} GB", 564, 198, 210, 24, 15, "$muted"),
        {"type": "graph", "value": "gpu_temp", "x": 564, "y": 230, "w": 206, "h": 56, "color": "$accent2",
         "min": 25, "max": 100, "fill": True},
        # RAM、磁盘与运行状态占满底部整行；非游戏屏不再保留 FPS 区域和空白面板。
        P(16, 310, 768, 156),
        T("RAM  {ram_used} / {ram_total} GB", 40, 318, 430, 26, 17, font=NUM),
        T("{ram_percent:.0f}%", 612, 318, 148, 26, 17, "$muted", align="right"),
        {"type": "bar", "value": "ram_percent", "x": 40, "y": 348, "w": 720, "h": 10, "color": "$accent2",
         "warn_at": 90},
        {"type": "drives", "x": 40, "y": 368, "w": 720, "h": 92, "max": 3, "size": 15, "bar": "$accent",
         "muted": "$muted", "color": "$text"},
    ]
    return {"name": name, "duration": 20, "enabled": True, "background": dict(BG), "widgets": w}


def clock_screen(name="时钟与天气"):
    """Relógio grande, previsão do tempo e um espaço para o GIF do usuário."""
    w = [
        P(24, 24, 300, 300),
        {"type": "media", "file": "", "x": 32, "y": 32, "w": 284, "h": 284, "fit": "cover", "radius": 12,
         "placeholder": "在此放置 GIF"},
        T("{time}", 340, 30, 440, 130, 120, font=TITLE, align="center"),
        T("{date} {weekday}", 340, 160, 440, 34, 24, "$muted", align="center"),
        {"type": "weather_icon", "x": 380, "y": 206, "w": 110, "h": 100, "color": "$text", "color2": "$accent"},
        T("{weather_temp}°", 500, 206, 160, 100, 72, font=TITLE),
        T("{weather_desc}", 640, 224, 150, 30, 18, "$accent"),
        T("{weather_city}", 640, 256, 150, 30, 16, "$muted"),
        P(24, 340, 752, 124),
        {"type": "forecast", "x": 40, "y": 346, "w": 720, "h": 112, "days": 5, "size": 17, "color": "$text",
         "muted": "$muted", "icon_color": "$text", "icon_color2": "$accent"},
    ]
    return {"name": name, "duration": 12, "enabled": True, "background": dict(BG), "widgets": w}


def game_screen(name="游戏战局"):
    """只保留游戏时最常用的数据：大号 FPS、CPU/GPU 占用与温度、功耗、频率和内存。"""
    w = [
        P(196, 16, 408, 328, radius=22, outline="#ffffff12", outline_width=1),
        T("{fps} FPS", 204, 42, 392, 132, 94, "$accent", NUM, "center"),
        T("游戏帧率", 210, 178, 380, 30, 20, "$muted", NUM, "center"),
        T("{fps_app}", 210, 210, 380, 30, 22, "$text", align="center"),
        T("{frametime}", 214, 265, 108, 38, 30, "$accent2", NUM, "center"),
        T("帧时间 ms", 214, 302, 108, 22, 15, "$muted", align="center"),
        T("{cpu_power}", 362, 265, 108, 38, 30, "$accent", NUM, "center"),
        T("CPU 功耗 W", 362, 302, 108, 22, 15, "$muted", align="center"),
        T("{gpu_power}", 510, 265, 108, 38, 30, "$accent2", NUM, "center"),
        T("GPU 功耗 W", 510, 302, 108, 22, 15, "$muted", align="center"),
        P(16, 16, 172, 328, radius=20, outline="#ffffff12", outline_width=1),
        {"type": "brand", "device": "cpu", "x": 28, "y": 28, "w": 148, "h": 29, "color": "$text", "font": "$font_num", "style": "badge"},
        T("{cpu_percent:.0f}%", 20, 72, 164, 66, 54, "$accent", NUM, "center"),
        T("{cpu_temp}℃", 20, 140, 164, 46, 34, "$text", NUM, "center"),
        {"type": "graph", "value": "cpu_temp", "x": 28, "y": 194, "w": 148, "h": 72, "color": "$accent", "min": 25, "max": 100, "fill": True},
        T("{cpu_freq} MHz", 20, 286, 164, 28, 17, "$muted", align="center"),
        P(612, 16, 172, 328, radius=20, outline="#ffffff12", outline_width=1),
        {"type": "brand", "device": "gpu", "x": 624, "y": 28, "w": 148, "h": 29, "color": "$text", "font": "$font_num", "style": "badge"},
        T("{gpu_percent:.0f}%", 616, 72, 164, 66, 54, "$accent2", NUM, "center"),
        T("{gpu_temp:.0f}℃", 616, 140, 164, 46, 34, "$text", NUM, "center"),
        {"type": "graph", "value": "gpu_temp", "x": 624, "y": 194, "w": 148, "h": 72, "color": "$accent2", "min": 25, "max": 100, "fill": True},
        T("显存 {gpu_mem_used}/{gpu_mem_total} GB", 616, 286, 164, 28, 15, "$muted", align="center"),
        P(16, 360, 768, 104, radius=20, outline="#ffffff12", outline_width=1),
        T("内存  {ram_used} / {ram_total} GB", 32, 376, 500, 34, 24, "$text", NUM),
        T("{ram_percent:.0f}%", 588, 376, 180, 34, 24, "$accent2", NUM, "right"),
        {"type": "bar", "value": "ram_percent", "x": 32, "y": 424, "w": 736, "h": 14, "color": "$accent2", "bg": "#ffffff1a", "warn_at": 90},
    ]
    return {"name": name, "duration": 15, "enabled": True, "auto_on_game": True, "background": dict(BG), "widgets": w}


def music_stage_screen(name="音乐舞台"):
    """主题化 Apple Music 式正在播放页：封面、歌曲信息、进度与纵列同步歌词。"""
    w = [
        {"type": "album", "x": 30, "y": 44, "w": 220, "h": 220, "radius": 28, "accent": "$accent", "accent2": "$accent2"},
        T("{media_status}  ·  {media_app}", 270, 42, 480, 26, 15, "$accent", NUM),
        T("{media_title}", 268, 72, 486, 58, 36, "$text", NUM, fit=True),
        T("{media_artist}", 270, 130, 480, 38, 26, "$accent", fit=True),
        T("{media_album}", 270, 170, 480, 28, 18, "$muted", fit=True),
        {"type": "music", "style": "area", "x": 240, "y": 198, "w": 536, "h": 270, "bars": 64, "gap": 2,
         "color": "$accent", "color2": "$accent2", "color_react": True, "bg": "#00000000", "mirror": False, "peaks": False},
        {"type": "lyric", "x": 248, "y": 174, "w": 528, "h": 250, "size": 64, "font": NUM, "color": "$text",
         "muted": "$muted", "show_translation": True},
        {"type": "bar", "value": "media_progress", "x": 34, "y": 302, "w": 212, "h": 7, "color": "$accent",
         "bg": "#ffffff24", "warn_at": 101, "radius": 4},
        T("{media_position}", 34, 316, 96, 28, 17, "$text", NUM),
        T("{media_duration}", 140, 316, 106, 28, 17, "$muted", NUM, "right"),
    ]
    return {"name": name, "duration": 20, "enabled": True, "auto_on_music": True,
            "background": dict(BG), "widgets": w}


def music_full_screen(name="全屏音乐律动"):
    """高帧率全屏律动，叠加歌曲、进度、时间和少量系统状态。"""
    w = [
        {"type": "music", "style": "bars", "x": 20, "y": 158, "w": 760, "h": 310, "bars": 40, "gap": 4,
         "color": "$accent", "color2": "$accent2", "color_react": True, "bg": "#00000000", "mirror": True, "peaks": True},
        P(20, 12, 760, 132, radius=22, fill="#00000055", outline="#ffffff18", outline_width=1, show_if="{media_title}"),
        T("{media_title}", 58, 22, 450, 46, 36, "$text", NUM),
        T("{media_artist}  ·  {media_album}", 58, 68, 480, 28, 20, "$accent"),
        T("{media_status}  ·  {media_app}", 58, 98, 350, 24, 15, "$muted"),
        T("{media_position} / {media_duration}", 500, 96, 214, 26, 17, "$text", NUM, "right"),
        T("{time}", 628, 20, 124, 42, 34, "$accent2", NUM, "right"),
        T("{date} {weekday}", 586, 60, 166, 22, 13, "$muted", align="right"),
        {"type": "bar", "value": "media_progress", "x": 58, "y": 127, "w": 684, "h": 6, "color": "$accent", "bg": "#ffffff22", "warn_at": 101},
        {"type": "lyric", "x": 48, "y": 160, "w": 704, "h": 305, "size": 48, "font": "msyhbd.ttc", "color": "#F5F5F7",
         "muted": "#98989F", "show_translation": True},
    ]
    return {"name": name, "duration": 20, "enabled": True, "auto_on_music": True,
            "background": dict(BG), "widgets": w}


def hardware_screen(name="硬件仪表台"):
    """CPU、GPU 双仪表、温度曲线、内存、磁盘和线程统计。"""
    w = [
        T("{time}", 24, 10, 150, 42, 32, "$accent", NUM), T("硬件仪表台", 180, 14, 260, 36, 24, "$text", NUM),
        T("{hostname}  ·  已运行 {uptime}", 420, 20, 356, 28, 16, "$muted", align="right"),
        P(16, 58, 376, 262, radius=20, outline="#ffffff12", outline_width=1), {"type": "brand", "device": "cpu", "x": 28, "y": 72, "w": 350, "h": 28, "color": "$text"},
        {"type": "gauge", "value": "cpu_percent", "x": 24, "y": 108, "w": 150, "h": 150, "color": "$accent", "bg": "#ffffff1a", "label": "CPU", "warn_at": 90, "font": NUM},
        T("{cpu_temp}℃", 184, 108, 192, 62, 48, "$text", NUM), T("功耗  {cpu_power} W", 184, 170, 192, 30, 22, "$accent"),
        T("{cpu_freq} MHz  ·  {cpu_cores}", 184, 208, 200, 26, 17, "$muted"),
        {"type": "graph", "value": "cpu_temp", "x": 184, "y": 242, "w": 194, "h": 58, "color": "$accent", "min": 30, "max": 110, "thickness": 2, "fill": False},
        P(408, 58, 376, 262, radius=20, outline="#ffffff12", outline_width=1), {"type": "brand", "device": "gpu", "x": 420, "y": 72, "w": 350, "h": 28, "color": "$text"},
        {"type": "gauge", "value": "gpu_percent", "x": 416, "y": 108, "w": 150, "h": 150, "color": "$accent2", "bg": "#ffffff1a", "label": "GPU", "warn_at": 90, "font": NUM},
        T("{gpu_temp:.0f}℃", 576, 108, 192, 62, 48, "$text", NUM), T("功耗  {gpu_power} W", 576, 170, 192, 30, 22, "$accent2"),
        T("显存 {gpu_mem_used}/{gpu_mem_total} GB  ·  风扇 {gpu_fan:.0f}%", 576, 208, 200, 26, 15, "$muted"),
        {"type": "graph", "value": "gpu_temp", "x": 576, "y": 242, "w": 194, "h": 58, "color": "$accent2", "min": 30, "max": 100, "thickness": 2, "fill": False},
        P(16, 330, 768, 136, radius=20, outline="#ffffff12", outline_width=1),
        T("内存", 34, 346, 180, 28, 19, "$muted"),
        T("{ram_percent:.0f}%", 30, 374, 240, 56, 48, "$accent2", NUM),
        T("{ram_used} / {ram_total} GB", 472, 392, 288, 34, 24, "$text", NUM, "right"),
        {"type": "graph", "value": "ram_percent", "x": 32, "y": 430, "w": 736, "h": 27, "color": "$accent2", "min": 0, "max": 100, "thickness": 2, "fill": True},
    ]
    return {"name": name, "duration": 15, "enabled": True, "background": dict(BG), "widgets": w}


def network_storage_screen(name="网络与存储中心"):
    """下载上传、延迟抖动丢包、磁盘读写速度与各分区容量。"""
    w = [
        T("{time}", 24, 12, 150, 40, 32, "$accent", NUM), T("网络与存储", 190, 16, 300, 34, 24, "$text", NUM),
        P(16, 56, 376, 142, radius=20, outline="#ffffff12", outline_width=1), T("实时网速", 30, 68, 200, 26, 17, "$muted"),
        T("↓  {net_down:.2f} MB/s", 28, 100, 226, 44, 35, "$accent", NUM),
        {"type": "graph", "value": "net_down", "x": 260, "y": 102, "w": 116, "h": 34, "color": "$accent", "min": 0, "max": "auto", "thickness": 2, "fill": True},
        T("↑  {net_up:.2f} MB/s", 28, 146, 226, 42, 33, "$accent2", NUM),
        {"type": "graph", "value": "net_up", "x": 260, "y": 148, "w": 116, "h": 32, "color": "$accent2", "min": 0, "max": "auto", "thickness": 2, "fill": True},
        P(408, 56, 376, 142, radius=20, outline="#ffffff12", outline_width=1), T("网络质量", 422, 68, 180, 26, 17, "$muted"),
        T("{ping_ms} ms", 420, 104, 188, 56, 44, "$accent", NUM),
        T("抖动 {ping_jitter_ms} ms", 590, 112, 178, 28, 20, "$text", align="right"),
        T("丢包 {ping_loss}%", 590, 146, 178, 26, 19, "$muted", align="right"),
        {"type": "graph", "value": "ping_ms", "x": 422, "y": 166, "w": 150, "h": 24, "color": "$accent", "min": 0, "max": "auto", "thickness": 2, "fill": True},
        P(16, 208, 768, 256, radius=20, outline="#ffffff12", outline_width=1), T("磁盘读写", 30, 220, 200, 26, 17, "$muted"),
        T("读取 {disk_read_kbps:.2f} MB/s", 30, 246, 224, 32, 24, "$accent", NUM),
        {"type": "graph", "value": "disk_read_kbps", "x": 258, "y": 247, "w": 118, "h": 29, "color": "$accent", "min": 0, "max": "auto", "thickness": 2, "fill": True},
        T("写入 {disk_write_kbps:.2f} MB/s", 402, 246, 224, 32, 24, "$accent2", NUM),
        {"type": "graph", "value": "disk_write_kbps", "x": 630, "y": 247, "w": 122, "h": 29, "color": "$accent2", "min": 0, "max": "auto", "thickness": 2, "fill": True},
        {"type": "drives", "x": 30, "y": 286, "w": 740, "h": 164, "max": 3, "size": 20, "bar": "$accent", "muted": "$muted", "color": "$text", "warn_at": 90},
    ]
    return {"name": name, "duration": 15, "enabled": True, "background": dict(BG), "widgets": w}


def weather_life_screen(name="天气生活"):
    """当前天气、体感/湿度/风、日出日落、紫外线与五日预报。"""
    w = [
        T("{time}", 24, 12, 140, 40, 30, "$text", NUM), T("{date} {weekday}", 168, 20, 260, 28, 17, "$muted"),
        {"type": "weather_icon", "x": 44, "y": 54, "w": 142, "h": 128, "color": "$text", "color2": "$accent"},
        T("{weather_temp}°", 184, 48, 216, 112, 94, "$accent", NUM), T("{weather_desc}", 408, 60, 340, 42, 32, "$text", NUM),
        T("{weather_city}", 412, 106, 340, 30, 22, "$muted"),
        P(24, 172, 752, 86, radius=18, fill="#00000030", outline="#ffffff10", outline_width=1),
        T("体感 {weather_feels}℃  ·  湿度 {weather_hum}%  ·  风速 {weather_wind} km/h  ·  风向 {weather_wind_dir}°", 32, 184, 736, 30, 18, "$text", align="center"),
        T("降水概率 {weather_rain}%  ·  紫外线指数 {weather_uv}  ·  日出 {weather_sunrise}  ·  日落 {weather_sunset}", 24, 220, 752, 30, 18, "$accent2", align="center"),
        P(24, 270, 752, 186, radius=20, outline="#ffffff12", outline_width=1),
        {"type": "forecast", "x": 40, "y": 276, "w": 720, "h": 168, "days": 5, "size": 20, "color": "$text", "muted": "$muted", "icon_color": "$text", "icon_color2": "$accent"},
    ]
    return {"name": name, "duration": 20, "enabled": True, "background": dict(BG), "widgets": w}


def minimal_clock_screen(name="极简时钟"):
    """大号时钟、日期、运行时长，仅用小天气和网络/进程点缀。"""
    w = [
        {"type": "weather_icon", "x": 614, "y": 28, "w": 64, "h": 60, "color": "$text", "color2": "$accent"},
        T("{weather_temp}°", 680, 30, 96, 52, 34, "$accent", NUM, "right"),
        T("{time}", 60, 88, 680, 190, 168, "$text", TITLE, "center", shadow=True),
        T("{date}  {weekday}", 100, 288, 600, 42, 30, "$accent", align="center"),
        T("已运行 {uptime}", 100, 344, 600, 30, 20, "$muted", align="center"),
        T("{weather_city}  ·  {weather_desc}", 100, 390, 600, 28, 18, "$muted", align="center"),
    ]
    return {"name": name, "duration": 30, "enabled": True, "background": dict(BG), "widgets": w}


def system_brief_screen(name="系统运行简报"):
    """六张关键指标卡，底部显示系统统计和媒体播放状态。"""
    w = [
        T("{time}", 24, 12, 150, 40, 32, "$accent", NUM), T("{hostname}", 190, 16, 240, 30, 20, "$text", NUM),
        T("已运行 {uptime}", 520, 20, 256, 26, 16, "$muted", align="right"),
    ]
    cards = [("处理器温度", "{cpu_temp}℃", "$accent", 34, "cpu_temp"), ("显卡温度", "{gpu_temp:.0f}℃", "$accent2", 34, "gpu_temp"),
             ("内存占用", "{ram_percent:.0f}%", "$text", 34, "ram_percent"), ("下载速度", "{net_down:.2f} MB/s", "$accent2", 29, "net_down"),
             ("上传速度", "{net_up:.2f} MB/s", "$accent", 29, "net_up"), ("网络延迟", "{ping_ms} ms", "$text", 34, "ping_ms")]
    for i, (label, value, col, size, trend) in enumerate(cards):
        x, y = 16 + (i % 3) * 260, 62 + (i // 3) * 126
        w += [P(x, y, 248, 114, radius=20, outline="#ffffff10", outline_width=1), T(label, x + 16, y + 12, 216, 26, 17, "$muted"),
              T(value, x + 10, y + 38, 228, 42, size, col, NUM, "center"),
              {"type": "graph", "value": trend, "x": x + 16, "y": y + 80, "w": 216, "h": 27, "color": col,
               "min": 0, "max": 100 if trend in ("ram_percent",) else "auto", "thickness": 2, "fill": True}]
    w += [
        P(16, 320, 768, 146, radius=20, outline="#ffffff12", outline_width=1), T("系统与磁盘", 32, 330, 200, 26, 18, "$muted"),
        T("磁盘读取  {disk_read_kbps:.2f} MB/s   ·   写入  {disk_write_kbps:.2f} MB/s", 32, 362, 736, 32, 22, "$text", NUM),
        T("处理器 {cpu_freq} MHz · {cpu_cores}   ·   显卡 {gpu_power} W · 显存 {gpu_mem_used}/{gpu_mem_total} GB", 32, 400, 736, 28, 18, "$accent2", NUM),
        T("功耗 {cpu_power} W   ·   显卡风扇 {gpu_fan:.0f}% · {gpu_clock:.0f} MHz", 32, 432, 736, 26, 17, "$muted", NUM),
    ]
    return {"name": name, "duration": 15, "enabled": True, "background": dict(BG), "widgets": w}


LAYOUTS = {"dashboard": ("完整面板", "时钟、天气、带厂商标志的 CPU/GPU、内存与硬盘；FPS 仅在游戏触发屏显示。", dashboard),
           "clock": ("时钟与天气", "大时钟、5 日天气预报，以及用于放置 GIF 的区域。", clock_screen),
           "game": ("游戏战局", "超大字 FPS，左右 CPU/GPU 占用与温度，底部内存；游戏时自动显示。", game_screen),
           "music_stage": ("音乐舞台", "专辑封面、歌曲/歌手/专辑、播放进度与完整彩色音乐律动。", music_stage_screen),
           "music_full": ("全屏音乐律动", "高帧率全屏律动叠加歌曲、进度、播放器与少量硬件信息。", music_full_screen),
           "hardware": ("硬件仪表台", "CPU/GPU 双仪表、温度、功耗、频率、显存、风扇和大号内存卡。", hardware_screen),
           "network": ("网络与存储中心", "上下行网速、延迟、抖动、丢包、磁盘读写与分区容量。", network_storage_screen),
           "weather_life": ("天气生活", "当前天气、体感、湿度、风向、日出日落、紫外线和五日预报。", weather_life_screen),
           "minimal_clock": ("极简时钟", "超大时间、日期、运行时长与轻量天气信息。", minimal_clock_screen),
           "brief": ("系统运行简报", "CPU/GPU 温度、内存、下载、上传、延迟六张大卡，加系统与媒体状态。", system_brief_screen)}

# 新增预设布局的版本号。版本升级时，引擎会把配置里同名的旧预设副本自动迁移到新版布局。
PRESET_REVISIONS = {"game": 7, "music_stage": 19, "music_full": 13, "hardware": 8,
                    "network": 8, "weather_life": 7, "minimal_clock": 7, "brief": 9}

# 预设主题是一套完整的视觉方案：默认皮肤 + 背景装饰 + 推荐屏幕组合。
# 旧版内置皮肤名 → 去掉“风格”后缀的新名称；engine.load_config 会无损迁移已有配置。
SKIN_NAME_MIGRATIONS = {"苹果风格": "苹果", "简约风格": "简约", "极客风格": "极客", "赛博霓虹风格": "赛博霓虹",
                        "森系自然风格": "森系自然", "暖阳日落风格": "暖阳日落", "高达机甲风格": "高达机甲",
                        "EVE深空风格": "EVE深空", "摇滚粉蓝风格": "摇滚粉蓝", "EVA机库风格": "EVA机库"}

PRESET_THEMES = {
    "apple": {"name": "苹果主题", "skin": "苹果", "description": "石墨黑、蓝紫极光、磨砂圆角，适合日常监控与音乐。",
              "screens": ["brief", "music_stage", "game"]},
    "minimal": {"name": "简约主题", "skin": "简约", "description": "近黑留白、暖银与雾灰，只保留必要数据和呼吸感。",
                "screens": ["minimal_clock", "weather_life", "brief"]},
    "geek": {"name": "极客主题", "skin": "极客", "description": "黑绿终端、荧光绿与青色、网格扫描线，硬件监控氛围更强。",
             "screens": ["hardware", "network", "game", "music_full"]},
    "neon": {"name": "赛博霓虹", "skin": "赛博霓虹", "description": "未来都市夜色，洋红与电光青霓虹边框，适合游戏和音乐。",
             "screens": ["neon_pulse", "neon_game", "neon_music"]},
    "forest": {"name": "森系自然", "skin": "森系自然", "description": "深林绿与暖琥珀光雾，圆润自然的呼吸感监控排布。",
            "screens": ["forest_day", "forest_vitals", "forest_music", "game"]},
    "sunset": {"name": "暖阳日落", "skin": "暖阳日落", "description": "暮色珊瑚橙与蜂蜜金，温暖衬线大字和晚霞渐变。",
               "screens": ["sunset_evening", "sunset_game", "sunset_weather"]},
    "gundam": {"name": "高达主题", "skin": "高达机甲", "description": "蓝白红黄三色装甲、警示导轨、原创矢量芯片与显卡图标，热血硬朗的机甲 HUD。",
               "screens": ["gundam_armor", "gundam_battle", "gundam_maintenance"]},
    "eve": {"name": "EVE主题", "skin": "EVE深空", "description": "深空靛蓝、星云紫与冷青轨道光，原创矢量轨道仪、呼吸星场，安静而辽阔。",
            "screens": ["eve_bridge", "eve_warp", "eve_echo"]},
    "bocchi": {"name": "孤独摇滚主题", "skin": "摇滚粉蓝", "description": "糖果粉、电光青与柠檬黄的原创舞台美术，俏皮贴纸卡片、闪亮星屑与摇滚频谱。",
               "screens": ["bocchi_stage", "bocchi_gear", "bocchi_live"]},
    "eva": {"name": "EVA主题", "skin": "EVA机库", "description": "暗紫机库、荧光酸绿与警戒橙，原创生物监测 HUD、同步率仪表、曲线与呼吸扫描。",
            "screens": ["eva_bio", "eva_sync", "hardware", "network", "weather_life", "music_stage"]},
    "hacker": {"name": "黑客主题", "skin": "黑客终端", "description": "纯黑终端、矩阵代码雨、荧光绿与冰青数据流，命令行提示符、方括号面板和红色警戒线。",
               "screens": ["hacker_main", "hacker_trace", "hacker_game", "hardware", "network", "weather_life", "music_stage"]},
    "ink": {"name": "水墨山河", "skin": "水墨山河", "description": "宣纸暖白、墨绿远山与朱红印章，衬线大字和留白构图，安静而有意境。",
            "screens": ["ink_main", "ink_weather", "hardware", "network", "game", "music_stage"]},
    "tron": {"name": "TRON光轮", "skin": "TRON光轮", "description": "纯黑数字空间、冰蓝光轨与橙色识别盘，锐利网格和霓虹外框。",
             "screens": ["tron_main", "tron_game", "hardware", "network", "weather_life", "music_stage"]},
    "persona": {"name": "心之怪盗", "skin": "红黑漫画", "description": "原创红黑漫画分镜、斜切大字、星形与高对比撞色，张扬而富有节奏。",
                "screens": ["persona_main", "persona_game", "hardware", "network", "weather_life", "music_stage"]},
    "lab": {"name": "命运石实验室", "skin": "琥珀实验室", "description": "琥珀棕 CRT、绿色示波器、时间机器仪表与旧实验记录纸，复古科幻感。",
            "screens": ["lab_main", "lab_game", "hardware", "network", "weather_life", "music_stage"]},
    "nothing": {"name": "Nothing点阵", "skin": "Nothing点阵", "description": "纯黑、白灰点阵与红色脉冲，透明信息块、醒目数字和克制排版。",
               "screens": ["nothing_main", "nothing_game", "hardware", "network", "weather_life", "music_stage"]},
    "mac": {"name": "复古麦金塔", "skin": "经典麦金塔", "description": "米色桌面、经典窗口、黑色像素线框与复古蓝标题栏，像一台老式个人电脑。",
            "screens": ["mac_main", "mac_game", "hardware", "network", "weather_life", "music_stage"]},
    "tactical": {"name": "战术小队", "skin": "战术小队", "description": "橙蓝战队 HUD、深色战术面板、网格、警示刻度与战斗状态，硬朗直接。",
                "screens": ["tactical_main", "tactical_game", "hardware", "network", "weather_life", "music_stage"]},
}
PRESET_THEME_SKINS = {p["skin"] for p in PRESET_THEMES.values()}


def preset_theme_catalog():
    import preset_designs
    return preset_designs.catalog()


def _versioned(fn, key, version):
    def make(*args, **kwargs):
        screen = fn(*args, **kwargs)
        screen["preset_id"], screen["preset_version"] = key, version
        screen["skin"] = "苹果"
        return screen
    make.__name__ = fn.__name__
    return make


for _key, _version in PRESET_REVISIONS.items():
    _name, _desc, _fn = LAYOUTS[_key]
    LAYOUTS[_key] = (_name, _desc, _versioned(_fn, _key, _version))


# ---------------------------------------------------------------- skins prontas

def _s(colors, title="msyhbd.ttc", num="msyhbd.ttc", decor=()):
    return {**colors, "font_title": title, "font_num": num, "decor": list(decor)}


SKIN_PACKS = [
    {"name": "苹果", "inspired": "Apple iOS dark mode", "description": "石墨黑背景、柔和圆角卡片、系统蓝与紫色，克制而干净的苹果风。",
     "skin": _s({"bg1": "#050507", "bg2": "#1C1C22", "accent": "#0A84FF", "accent2": "#BF5AF2",
                 "text": "#F5F5F7", "muted": "#98989D", "panel": "#1C1C1ED9", "warn": "#FF453A"}, "msyhbd.ttc", "msyhbd.ttc",
                [D("aurora", 0, 0, 800, 480, "#0A84FF88", "#BF5AF280"),
                 D("motes", 0, 0, 800, 480, "#78C8FFD0", "#C38BFFD0", count=10, radius=2, speed=.9, seed=21,
                   animated=True)])},
    {"name": "简约", "inspired": "Minimal", "description": "近黑留白、暖银与雾灰配色，没有装饰干扰，只留下必要的数据和呼吸感。",
     "skin": _s({"bg1": "#050505", "bg2": "#171614", "accent": "#D8C7A3", "accent2": "#8E9AA3",
                 "text": "#F7F5F0", "muted": "#9A978F", "panel": "#171715EB", "warn": "#FF5A52"}, "NotoSerifSC-VF.ttf", "msyh.ttc",
                [D("glint", 48, 468, 704, 4, "#D8C7A380", "#F7F5F0F0", count=2, speed=.13, tail=112,
                   animated=True, overlay=True)])},
    {"name": "极客", "inspired": "Terminal / HUD", "description": "黑绿终端底色、荧光绿与青色强调、细网格与扫描线，数据和硬件感更强。",
     "skin": _s({"bg1": "#010403", "bg2": "#07130D", "accent": "#00FF9C", "accent2": "#00C8FF",
                 "text": "#E6FFF2", "muted": "#66AD95", "panel": "#06110CDB", "warn": "#FF4664"}, "simhei.ttf", "simhei.ttf",
                [D("aurora", 0, 0, 800, 480, "#00FF9C50", "#00C8FF48"),
                 D("grid", 0, 0, 800, 480, "#00FF9C12", "#00C8FF14", step=24, count=6),
                 D("scanlines", 0, 0, 800, 480, "#00000030", step=4),
                 D("scanbeam", 0, 0, 800, 480, "#00FF9C58", "#00FF9C58", period=7.5, tail=5, thickness=1,
                   animated=True)])},
    {"name": "赛博霓虹", "inspired": "Cyberpunk Neon", "description": "深夜紫黑、荧光洋红与电光青，霓虹描边和透视网格，未来都市感。",
     "skin": _s({"bg1": "#070318", "bg2": "#1B0A3A", "accent": "#FF2BD6", "accent2": "#00E5FF",
                 "text": "#F8F4FF", "muted": "#B7A7E0", "panel": "#100726D9", "warn": "#FFE14D"}, "msyhbd.ttc", "msyhbd.ttc",
                [D("aurora", 0, 0, 800, 480, "#FF2BD650", "#00E5FF48"),
                 D("grid", 0, 0, 800, 480, "#FF2BD618", "#00E5FF1C", step=32, count=4),
                 D("neon_rails", 2, 2, 796, 476, "#FF2BD6E6", "#00E5FFE6", speed=.07, tail=132, count=2, thickness=3,
                   animated=True, overlay=True)])},
    {"name": "森系自然", "inspired": "Nordic Forest", "description": "深林绿、鼠尾草绿与暖琥珀，柔和光雾和圆润卡片的自然气息。",
     "skin": _s({"bg1": "#07140F", "bg2": "#17382A", "accent": "#9BD8A5", "accent2": "#E7B76A",
                 "text": "#F4F6E9", "muted": "#A8C1B2", "panel": "#10281FE0", "warn": "#FF7B68"}, "NotoSerifSC-VF.ttf", "msyh.ttc",
                [D("aurora", 0, 0, 800, 480, "#72D59A50", "#F0B45C42"),
                 D("fireflies", 0, 0, 800, 480, "#B8F2A0FF", "#FFD27DFF", count=12, radius=3, speed=.62, seed=42,
                   animated=True, overlay=True)])},
    {"name": "暖阳日落", "inspired": "Golden Hour", "description": "暮色紫棕、珊瑚橙与蜂蜜金，柔和晚霞渐变和温暖的大字排版。",
     "skin": _s({"bg1": "#171021", "bg2": "#3A1E2D", "accent": "#FF8A5B", "accent2": "#FFD27D",
                 "text": "#FFF7EC", "muted": "#D8B8A8", "panel": "#2A1725DE", "warn": "#FF506B"}, "NotoSerifSC-VF.ttf", "msyhbd.ttc",
                [D("aurora", 0, 0, 800, 480, "#FF6B6A50", "#FFD16648"),
                 D("embers", 0, 0, 800, 480, "#FF8A5BFF", "#FFD27DFF", count=15, radius=2, speed=1.05, seed=88,
                   animated=True, overlay=True)])},
    {"name": "高达机甲", "inspired": "Mecha anime · original fan palette", "description": "蓝白红黄三色装甲、深海军工蓝底色、六边形装甲网与金蓝浮动粒子，硬朗而有热血感。",
     "skin": _s({"bg1": "#040A14", "bg2": "#102840", "accent": "#3D9BFF", "accent2": "#FFD447",
                 "text": "#F4F8FF", "muted": "#9BB6D6", "panel": "#0A182AE6", "warn": "#FF4D4D"}, "simhei.ttf", "msyhbd.ttc",
                [D("hex", 0, 0, 800, 480, "#4D9FFF12", "#FFD4470D", step=26, seed=7),
                 D("motes", 0, 0, 800, 480, "#67B8FFE0", "#FFD447E0", count=14, radius=2, speed=.85, seed=77,
                   animated=True)])},
    {"name": "EVE深空", "inspired": "EVE Online · original cosmic fan theme", "description": "深空靛蓝、星云蓝紫与冷青轨道光，星点呼吸明灭，像飞船舷窗外的静谧宇宙。",
     "skin": _s({"bg1": "#02050D", "bg2": "#101A3C", "accent": "#62E4FF", "accent2": "#FFB86B",
                 "text": "#EAF7FF", "muted": "#8EA9C9", "panel": "#081426D9", "warn": "#FF6B81"}, "ZCOOLQingKeHuangYou-Regular.ttf", "msyhbd.ttc",
                [D("aurora", 0, 0, 800, 480, "#1E7BFF3C", "#7A4DFF40"),
                 D("starfield", 0, 0, 800, 480, "#C9EEFFE8", "#8FD8FFFF", count=48, speed=1.05, seed=77,
                   animated=True)])},
    {"name": "摇滚粉蓝", "inspired": "Bocchi the Rock! · original fan stage theme", "description": "糖果粉、电光青、柠檬黄与深紫底，四角星闪光和舞台灯般的明亮撞色，俏皮有活力。",
     "skin": _s({"bg1": "#1B0D2E", "bg2": "#4A174D", "accent": "#FF5FA8", "accent2": "#36D9FF",
                 "text": "#FFF8FD", "muted": "#D4B4E6", "panel": "#26113BE0", "warn": "#FFE45E"}, "ZCOOLKuaiLe-Regular.ttf", "msyhbd.ttc",
                [D("aurora", 0, 0, 800, 480, "#FF4F9A55", "#3AD8FF45"),
                 D("stars", 0, 0, 800, 480, "#FFE45E90", "#FF8FC7B0", count=28, seed=31),
                 D("sparkles", 0, 0, 800, 480, "#FFE45EFF", "#72F0FFFF", count=13, radius=1.0, speed=1.05, seed=64,
                   animated=True, overlay=True)])},
    {"name": "EVA机库", "inspired": "Evangelion · original fan biotech HUD", "description": "暗紫机库、荧光酸绿、警戒橙与六边形生物装甲网，低饱和冷光中带一点危险感。",
     "skin": _s({"bg1": "#080312", "bg2": "#24103D", "accent": "#8CFF3F", "accent2": "#FF8A3D",
                 "text": "#F7F1FF", "muted": "#B9A5D9", "panel": "#150B28E2", "warn": "#FF4F5E"}, "simhei.ttf", "msyhbd.ttc",
                [D("hex", 0, 0, 800, 480, "#A36BFF18", "#8CFF3F0D", step=25, seed=11),
                 D("scanbeam", 0, 0, 800, 480, "#8CFF3F58", "#8CFF3F58", period=8.5, tail=6, thickness=1, animated=True)])},
    {"name": "黑客终端", "inspired": "Matrix code rain · terminal culture", "description": "纯黑终端、矩阵绿色代码雨、冰青命令提示符、细网格与红色警戒点，克制而冷峻。",
     "skin": _s({"bg1": "#000402", "bg2": "#03120A", "accent": "#39FF14", "accent2": "#36F1CD",
                 "text": "#EAFFF0", "muted": "#91D6A6", "panel": "#020A06EB", "warn": "#FF3B5C"}, "simhei.ttf", "msyhbd.ttc",
                [D("grid", 0, 0, 800, 480, "#39FF1410", "#36F1CD0D", step=32, count=4),
                 D("matrix_rain", 0, 0, 800, 480, "#39FF1480", "#C8FFD6F0", pitch=28, row_height=16, trail=11, speed=34, seed=23, animated=True)])},
    {"name": "水墨山河", "inspired": "Chinese ink-wash landscape", "description": "宣纸暖白、墨绿远山、朱红印章与琥珀光雾，衬线字体和留白排版。",
     "skin": _s({"bg1": "#F4EFE3", "bg2": "#D9CDB7", "accent": "#9F281F", "accent2": "#173B34", "text": "#17130F", "muted": "#4C4238", "panel": "#F8F2E6E8", "warn": "#B63A2E"}, "NotoSerifSC-VF.ttf", "NotoSerifSC-VF.ttf",
                [D("aurora", 0, 0, 800, 480, "#8FA99A55", "#D8B06A42"), D("motes", 0, 0, 800, 480, "#3E5C5370", "#B63A2E66", count=9, radius=2, speed=.55, seed=19, animated=True),
                 D("ink_bamboo", 0, 0, 800, 480, "#2D4A4380", "#B63A2E70", seed=31, animated=True, overlay=True)])},
    {"name": "TRON光轮", "inspired": "TRON light cycle grid", "description": "纯黑数字空间、冰蓝网格光轨与橙色识别盘，锐利冷光、强烈未来感。",
     "skin": _s({"bg1": "#010307", "bg2": "#061525", "accent": "#00E5FF", "accent2": "#FFA333", "text": "#F0FCFF", "muted": "#9CDDEB", "panel": "#03101BE6", "warn": "#FF6A00"}, "simhei.ttf", "msyhbd.ttc",
                [D("grid", 0, 0, 800, 480, "#00E5FF1B", "#FF8A0018", step=26, count=4), D("aurora", 0, 0, 800, 480, "#006AFF25", "#00E5FF1C"),
                 D("scanbeam", 0, 0, 800, 480, "#00E5FF58", "#FF8A0058", period=6.8, tail=5, thickness=1, animated=True),
                 D("light_disc", 0, 0, 800, 480, "#00E5FF99", "#FF8A0099", animated=True, overlay=True)])},
    {"name": "红黑漫画", "inspired": "Stylized manga UI · original fan design", "description": "原创红黑分镜、高对比白字、星形与斜向漫画速度线，张扬又醒目。",
     "skin": _s({"bg1": "#070607", "bg2": "#1C0508", "accent": "#FF3042", "accent2": "#FFFFFF", "text": "#FFF9F6", "muted": "#E5D4D1", "panel": "#111012F2", "warn": "#FFD400"}, "msyhbd.ttc", "msyhbd.ttc",
                [D("rays", 0, 0, 800, 480, "#E600121C", "#FFFFFF08", count=28, cx=.88, cy=.10), D("stars", 0, 0, 800, 480, "#FFFFFF60", "#E6001270", count=18, seed=13),
                 D("star_burst", 0, 0, 800, 480, "#FFFFFFB0", "#FFD400D0", count=7, seed=18, animated=True, overlay=True)])},
    {"name": "琥珀实验室", "inspired": "Retro time-machine laboratory · original fan design", "description": "琥珀棕 CRT、绿色示波器、数码管与旧实验纸，时间机器般的复古科幻感。",
     "skin": _s({"bg1": "#120C06", "bg2": "#2B1C0D", "accent": "#FFC15C", "accent2": "#8CFF9B", "text": "#FFF1D6", "muted": "#D6BE9B", "panel": "#1B120AE8", "warn": "#FF5C4D"}, "ZCOOLQingKeHuangYou-Regular.ttf", "msyhbd.ttc",
                [D("grid", 0, 0, 800, 480, "#FFB34712", "#7CFF8A0D", step=30, count=4), D("scanlines", 0, 0, 800, 480, "#00000034", step=4),
                 D("scanbeam", 0, 0, 800, 480, "#FFB34748", "#FFB34748", period=9.0, tail=7, thickness=1, animated=True),
                 D("gears", 0, 0, 800, 480, "#FFB34770", "#7CFF8A70", animated=True, overlay=True)])},
    {"name": "Nothing点阵", "inspired": "Nothing OS dot-matrix minimalism", "description": "纯黑、白灰点阵与红色强调，信息直接、字形醒目、透明层级克制。",
     "skin": _s({"bg1": "#000000", "bg2": "#050505", "accent": "#FFFFFF", "accent2": "#FF5148", "text": "#FFFFFF", "muted": "#C2C2C2", "panel": "#0B0B0BE8", "warn": "#FF3B30"}, "ZCOOLQingKeHuangYou-Regular.ttf", "msyhbd.ttc",
                [D("dot_matrix", 0, 0, 800, 480, "#FFFFFF16", "#FF3B3018", step=16, count=5),
                 D("dot_glyph", 0, 0, 800, 480, "#FFFFFF70", "#FF3B3099", animated=True, overlay=True)])},
    {"name": "经典麦金塔", "inspired": "Classic Macintosh personal computer", "description": "米色桌面、经典蓝标题栏、黑色像素线框与旧式系统窗口，温暖怀旧。",
     "skin": _s({"bg1": "#EDE6D5", "bg2": "#D8CEB7", "accent": "#11161C", "accent2": "#164B91", "text": "#141413", "muted": "#45413B", "panel": "#F8F4E9F2", "warn": "#C94132"}, "simhei.ttf", "msyhbd.ttc",
                [D("scanlines", 0, 0, 800, 480, "#00000009", step=4), D("pixel_computer", 340, 10, 120, 48, "#1D1D1BCC", "#2F65A7E0", animated=True, overlay=True)])},
    {"name": "霓虹夜色", "inspired": "", "description": "深夜蓝与紫色渐变，搭配青色和粉色高光。",
     "skin": _s({"bg1": "#0e1430", "bg2": "#3a1250", "accent": "#00dcff", "accent2": "#ff4fa0", "text": "#f0f2ff",
                 "muted": "#9aa3cc", "panel": "#ffffff14", "warn": "#ff5050"})},
    {"name": "赛亚人", "inspired": "Dragon Ball Z", "description": "橙色与深蓝配色，能量爆发和金色光环。",
     "skin": _s({"bg1": "#2a0e00", "bg2": "#0a1a4a", "accent": "#ff8c00", "accent2": "#ffd400", "text": "#fff6e8",
                 "muted": "#ffcf9e", "panel": "#00000070", "warn": "#ff2b2b"}, "msyhbd.ttc", "msyhbd.ttc",
                [D("rays", 0, 0, 800, 480, "#ff8c001c", "#ffd4000c", count=32, cx=0.9, cy=0.05),
                 D("glow", 520, -120, 400, 300, "#ffd40066")])},
    {"name": "超级赛亚人蓝", "inspired": "Dragon Ball Super", "description": "电光蓝、闪耀气场与点点繁星。",
     "skin": _s({"bg1": "#00122e", "bg2": "#06306b", "accent": "#3fd0ff", "accent2": "#b0f4ff", "text": "#ffffff",
                 "muted": "#9fd8ff", "panel": "#00000060", "warn": "#ff4d6d"}, "msyhbd.ttc", "msyhbd.ttc",
                [D("glow", -100, 200, 500, 400, "#3fd0ff55"), D("glow", 500, -150, 450, 350, "#b0f4ff40"),
                 D("stars", 0, 0, 800, 480, "#b0f4ff70", "#3fd0ff90", count=50)])},
    {"name": "龙珠", "inspired": "Dragon Ball", "description": "绿色夜空、星海与角落里的水晶球。",
     "skin": _s({"bg1": "#06140c", "bg2": "#14361d", "accent": "#ffa21f", "accent2": "#ff5a1f", "text": "#fffbe6",
                 "muted": "#c9e6b8", "panel": "#00000080", "warn": "#ff3030"}, "msyhbd.ttc", "msyhbd.ttc",
                [D("stars", 0, 0, 800, 480, "#fffbe660", "#ffa21f80", count=45, seed=12),
                 D("orb", -30, 390, 110, 110, "#ffa21f", "#d4161b", count=4, opacity=0.45),
                 D("orb", 730, -35, 100, 100, "#ffa21f", "#d4161b", count=1, opacity=0.45)])},
    {"name": "木叶忍者", "inspired": "Naruto", "description": "橙黑配色搭配大型漩涡图案。",
     "skin": _s({"bg1": "#140a03", "bg2": "#4a1d00", "accent": "#ff7a00", "accent2": "#2e7dff", "text": "#fff3e0",
                 "muted": "#ffbf80", "panel": "#00000070", "warn": "#ff2b2b"}, "msyhbd.ttc", "msyhbd.ttc",
                [D("spiral", 470, -60, 420, 420, "#ff7a0028", "#ff7a0040", count=4, thickness=14)])},
    {"name": "战术小队", "inspired": "Tactical squad HUD · original fan design", "description": "深色战术 HUD、橙蓝战队配色、细网格、警示刻度与战斗状态，硬朗直接。",
     "skin": {**_s({"bg1": "#090D12", "bg2": "#182430", "accent": "#FFB43D", "accent2": "#72BEFF", "text": "#F3F7FB",
                 "muted": "#AFBDCC", "panel": "#111923E6", "warn": "#FF4655"}, "simhei.ttf", "msyhbd.ttc",
                [D("grid", 0, 0, 800, 480, "#FFFFFF0D", "#F5A62318", step=24, count=4), D("chevrons", 0, 0, 800, 480, "#F5A62312", "#5AA9E612", count=3),
                 D("motes", 0, 0, 800, 480, "#F5A623A0", "#5AA9E6A0", count=8, radius=2, speed=.6, seed=47, animated=True),
                 D("radar", 0, 0, 800, 480, "#F5A62380", "#5AA9E6B0", animated=True, overlay=True)]), "_pack_version": 3}},
    {"name": "军事行动", "inspired": "Call of Duty", "description": "军绿色、迷彩与扫描线。",
     "skin": _s({"bg1": "#0a0c08", "bg2": "#2a2f1f", "accent": "#c9d36a", "accent2": "#d7c58a", "text": "#eeeadf",
                 "muted": "#a39f8a", "panel": "#00000070", "warn": "#e04040"}, "msyhbd.ttc", "msyhbd.ttc",
                [D("camo", 0, 0, 800, 480, "#3b4226a0", "#1b1f12a0", count=80),
                 D("scanlines", 0, 0, 800, 480, "#00000030", step=3)])},
    {"name": "自由城", "inspired": "GTA IV", "description": "棕褐色夜景，楼宇窗灯点点。",
     "skin": _s({"bg1": "#14140f", "bg2": "#3b3a2e", "accent": "#e8d8a0", "accent2": "#9bb7c9", "text": "#f2efe6",
                 "muted": "#a8a596", "panel": "#00000070", "warn": "#d9534f"}, "msyhbd.ttc", "msyhbd.ttc",
                [D("glow", 150, 200, 600, 400, "#e8d8a030"),
                 D("skyline", 0, 330, 800, 150, "#0c0c09c0", "#e8d8a060", seed=8)])},
    {"name": "嘉年华", "inspired": "Forza Horizon", "description": "粉黄撞色、赛道条纹与棋盘格。",
     "skin": _s({"bg1": "#14002b", "bg2": "#5a0a5e", "accent": "#ff2e88", "accent2": "#ffb800", "text": "#ffffff",
                 "muted": "#ffc7e3", "panel": "#0000005c", "warn": "#ff3b3b"}, "msyhbd.ttc", "msyhbd.ttc",
                [D("stripes", 380, 0, 420, 110, "#ff2e8870", "#ffb80070", count=3, thickness=22, cx=0.3),
                 D("speedlines", 0, 0, 800, 480, "#ffffff10", "#ff2e8820", count=40, seed=6),
                 D("checker", 0, 0, 800, 6, "#ffffffcc", "#000000cc", step=6)])},
]


# 对比度修订版本：已安装配置里同名的旧皮肤会自动升级为更清晰的新配色。
for _pack in SKIN_PACKS:
    if _pack["name"] in {"水墨山河", "TRON光轮", "红黑漫画", "琥珀实验室", "Nothing点阵", "经典麦金塔", "黑客终端"}:
        _pack["skin"]["_pack_version"] = 2
    elif _pack["name"] == "战术小队":
        _pack["skin"]["_pack_version"] = 4


def builtin_skins():
    return {p["name"]: copy.deepcopy(p["skin"]) for p in SKIN_PACKS}


def catalog():
    return [{k: p[k] for k in ("name", "inspired", "description")} for p in SKIN_PACKS]


def pack(name):
    return next((p for p in SKIN_PACKS if p["name"] == name), None)
