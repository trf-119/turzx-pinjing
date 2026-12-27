"""每个预设屏幕的独立动态背景皮肤。由主题色派生，不写入全局皮肤下拉列表。"""
import hashlib

from themes import D

BG_VERSION = 2


def _rgb(h):
    h = (h or "#000000").lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hex(rgb):
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(v)))) for v in rgb)


def _mix(a, b, t):
    x, y = _rgb(a), _rgb(b)
    return _hex(x[i] * (1 - t) + y[i] * t for i in range(3))


def _a(color, alpha):
    return (_mix(color, "#000000", 0) if not color.startswith("#") else color[:7]) + "%02X" % max(0, min(255, int(alpha)))


ROLE_TAGS = {"status": "running", "music": "music", "game": "game", "hardware": "hardware", "network": "network",
             "weather": "weather", "clock": "clock", "media": "media"}


def apply_screen_background(screen, theme, role, design_id="", base_palette=None):
    """按主题角色派生独立背景；base_palette 供 AI 自定义主题覆盖内置配色。"""
    themes = __import__("themes")
    base = dict(base_palette) if base_palette else themes.builtin_skins().get(themes.PRESET_THEMES[theme]["skin"])
    if not base:
        return screen
    custom = base_palette is not None
    role = role if role in ROLE_TAGS else "status"
    tag = ROLE_TAGS[role]
    bg1, bg2, ac1, ac2 = (base[k] for k in ("bg1", "bg2", "accent", "accent2"))
    seed = int(hashlib.sha1((theme + "|" + design_id).encode()).hexdigest()[:6], 16)
    # 各角色在主题原色基础上进行不同方向的混合，保持同一主题家族又能一眼区分屏幕。
    blend = {"running": (.00, .00), "music": (.34, .50), "game": (.52, .40), "hardware": (.25, .12),
             "network": (.16, .42), "weather": (.38, .28), "clock": (.08, .18), "media": (.46, .32)}[tag]
    c1 = _mix(bg1, ac2 if role in ("music", "weather", "media") else ac1, blend[0])
    c2 = _mix(bg2, ac1 if role in ("music", "network", "clock") else ac2, blend[1])
    # 同一主题里同角色的多个屏幕也使用不同色相偏移，保证每一屏的背景都独一无二。
    tint = (seed % 23) / 22.0 * .13
    c1 = _mix(c1, ac2 if role in ("music", "weather", "media") else ac1, tint * .48)
    c2 = _mix(c2, ac1 if role in ("music", "network", "clock") else ac2, tint * .72)
    direction = {"running": "diagonal", "music": "vertical", "game": "horizontal", "hardware": "diagonal",
                 "network": "horizontal", "weather": "vertical", "clock": "vertical", "media": "diagonal"}[tag]
    screen["background"] = {"type": "gradient", "color1": c1, "color2": c2, "direction": direction}
    hi = ac2 if role in ("music", "game", "weather") else ac1
    lo = ac1 if hi == ac2 else ac2

    def tone(original, slot):
        """内置主题保持原色；AI 主题把固定强调色映射到用户配色。"""
        if not custom:
            return original
        return hi if slot == "hi" else lo

    d = []

    def add(style, x=0, y=0, w=800, h=480, col=None, col2=None, **kw):
        # 结构底纹（极光、网格、射线、扫描线、点阵）只绘制一次并缓存；真正运动的光点、雨、轨道等逐帧更新。
        animated = kw.pop("animated", style not in {"aurora", "grid", "hex", "rays", "scanlines", "dot_matrix"})
        d.append(D(style, x, y, w, h, col or _a(hi, 110), col2 or _a(lo, 70), animated=animated, **kw))

    if theme in ("apple", "minimal", "sunset", "bocchi", "forest"):
        if theme == "apple": add("aurora", col=_a(tone("#2997FF", "hi"), 42), col2=_a(tone("#BF5AF2", "lo"), 40)); add("sparkles" if role == "music" else "motes", count=12 if role == "music" else 9, radius=1.15 if role == "music" else 2, speed=.75 if theme == "apple" else .95, seed=seed % 997, overlay=True, col=_a(hi, 150), col2=_a(lo, 135))
        elif theme == "minimal": add("motes", count=7, radius=1.4, speed=.42, seed=seed % 997, overlay=True, col=_a(hi, 75), col2=_a(lo, 65))
        elif theme == "sunset": add("aurora", col=_a(hi, 45), col2=_a(lo, 38)); add("embers" if role in ("music", "game", "clock") else "sparkles", count=11, radius=2 if role != "music" else 1.1, speed=.86, seed=seed % 997, overlay=True, col=_a(hi, 175), col2=_a(lo, 160))
        elif theme == "bocchi": add("aurora", col=_a(hi, 58), col2=_a(lo, 46)); add("sparkles", count=14, radius=1.05, speed=1.0 + (seed % 3) * .08, seed=seed % 997, overlay=True, col=_a(tone("#FFE45E", "hi"), 220), col2=_a(tone("#72F0FF", "lo"), 220))
        else: add("aurora", col=_a(hi, 46), col2=_a(lo, 38)); add("fireflies", count=14 if role in ("music", "weather") else 11, radius=3, speed=.62, seed=seed % 997, overlay=True, col=_a("#B8F2A0", 220), col2=_a("#FFD27D", 210))
    elif theme in ("geek", "hacker", "eva", "tron"):
        palette = (ac1, ac2) if custom else {"geek": ("#00FF9C", "#00C8FF"), "hacker": ("#39FF14", "#36F1CD"), "eva": ("#8CFF3F", "#FF8A3D"), "tron": ("#00E5FF", "#FF8A00")}[theme]
        if theme == "geek": add("grid", col=_a(palette[0], 20), col2=_a(palette[1], 18), step=24 + (seed % 3) * 4, count=4)
        elif theme == "tron": add("grid", col=_a(palette[0], 26), col2=_a(palette[1], 24), step=26, count=4)
        elif theme == "hacker": add("grid", col=_a(palette[0], 17), col2=_a(palette[1], 15), step=30, count=4); add("matrix_rain", col=_a(palette[0], 120), col2=_a("#C8FFD6", 230), pitch=26 + (seed % 3) * 2, row_height=16, trail=9, speed=30 + (seed % 4) * 3, seed=seed % 997)
        else: add("hex", col=_a(tone("#A36BFF", "lo"), 25), col2=_a(palette[0], 16), step=25, seed=seed % 997)
        if theme == "hacker": add("scanbeam", col=_a(palette[0], 88), col2=_a(palette[0], 88), period=6.5 + (2 if role == "game" else 0), tail=5, thickness=1)
        elif role in ("game", "music", "media"): add("light_disc" if theme == "tron" else "sparkles", col=_a(palette[0], 155), col2=_a(palette[1], 150), count=8, radius=1.1, speed=.9, seed=seed % 997, overlay=True)
        elif theme == "tron": add("scanbeam", col=_a(palette[0], 86), col2=_a(palette[1], 86), period=6.5, tail=6, thickness=1)
        else: add("motes", col=_a(palette[0], 170), col2=_a(palette[1], 160), count=10, radius=2, speed=.8, seed=seed % 997, overlay=True)
    elif theme in ("neon", "gundam", "tactical", "lab", "persona", "nothing", "mac", "ink", "eve"):
        if theme == "neon": add("aurora", col=_a(hi, 48), col2=_a(lo, 42)); add("neon_rails", col=_a(tone("#FF2BD6", "hi"), 190), col2=_a(tone("#00E5FF", "lo"), 190), speed=.055 + (seed % 3) * .008, tail=112, count=2, thickness=2, overlay=False) if role in ("game", "music", "media", "clock") else add("sparkles", col=_a(hi, 190), col2=_a(lo, 180), count=12, radius=1.0, speed=.95, seed=seed % 997, overlay=True)
        elif theme == "gundam": add("hex", col=_a(tone("#4D9FFF", "hi"), 24), col2=_a(tone("#FFD447", "lo"), 17), step=26, seed=seed % 997); add("radar" if role in ("game", "network") else "motes", col=_a(hi, 150), col2=_a(lo, 145), count=12, radius=2, speed=.8, seed=seed % 997, overlay=True)
        elif theme == "tactical": add("grid", col=_a(tone("#FFFFFF", "hi"), 15), col2=_a(tone("#F5A623", "lo"), 24), step=24, count=4); add("radar" if role in ("game", "network", "hardware") else "motes", col=_a(hi, 150), col2=_a(lo, 160), count=10, radius=2, speed=.68, seed=seed % 997, overlay=True)
        elif theme == "lab": add("grid", col=_a(hi, 20), col2=_a(lo, 18), step=30, count=4); add("gears" if role in ("hardware", "clock", "music") else "scanbeam", col=_a(hi, 125), col2=_a(lo, 120), period=7.5, tail=6, thickness=1, overlay=True)
        elif theme == "persona": add("rays", col=_a(tone("#FF3042", "hi"), 32), col2=_a(tone("#FFFFFF", "lo"), 10), count=26 + (seed % 3) * 2, cx=.16 + (seed % 5) * .17, cy=.15 + (seed % 3) * .25); add("star_burst", col=_a(tone("#FFFFFF", "hi"), 190), col2=_a(tone("#FFD400", "lo"), 220), count=7 + seed % 3, seed=seed % 997, overlay=True)
        elif theme == "nothing": add("dot_matrix", col=_a(tone("#FFFFFF", "hi"), 25), col2=_a(tone("#FF5148", "lo"), 30), step=16, count=5); add("dot_glyph", col=_a(tone("#FFFFFF", "hi"), 120), col2=_a(tone("#FF5148", "lo"), 170), speed=.9 + (seed % 3) * .1, overlay=True) if role in ("music", "network", "game", "clock") else add("motes", col=_a(tone("#FFFFFF", "hi"), 115), col2=_a(tone("#FF5148", "lo"), 145), count=8, radius=1.5, speed=.6, seed=seed % 997, overlay=True)
        elif theme == "mac": add("scanlines", col=_a("#000000", 9), step=4); add("motes" if role not in ("clock", "music") else "sparkles", col=_a(ac2, 125), col2=_a(ac1, 120), count=8, radius=1.5 if role not in ("clock", "music") else .95, speed=.55, seed=seed % 997, overlay=True); add("pixel_computer", x=620 if role in ("music", "game") else 340, y=10, w=120, h=48, col=_a(ac1, 150), col2=_a(ac2, 210), overlay=True)
        elif theme == "ink": add("aurora", col=_a(tone("#8FA99A", "hi"), 58), col2=_a(tone("#D8B06A", "lo"), 46)); add("ink_bamboo" if role in ("weather", "music", "clock") else "motes", col=_a(tone("#2D4A43", "hi"), 105), col2=_a(tone("#9F281F", "lo"), 90), count=8, radius=1.8, speed=.5, seed=seed % 997, overlay=True)
        else: add("aurora", col=_a(hi, 44), col2=_a(lo, 38)); add("orbit" if role in ("hardware", "clock", "game") else "starfield", col=_a(hi, 145), col2=_a(lo, 160), count=42 if role not in ("hardware", "clock", "game") else 3, speed=.95, seed=seed % 997, overlay=True)
    screen["bg_decor"] = d
    screen["_bg_variant_version"] = BG_VERSION
    return screen

