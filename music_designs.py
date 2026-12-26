"""18 套主题各自独立的音乐播放器版式。

统一保留：真实专辑封面、歌名/歌手/专辑、主题歌词、真实进度、单幅不镜像极光山峦。
每套主题分别定义几何布局；颜色、字体、圆角、背景装饰全部来自当前主题皮肤。
"""


# album=(x,y,w,h,radius), info=(x,y,w,title_size), lyric=(x,y,w,h,size),
# progress=(x,y,w), visual=(x,y,w,h,bars)
SPECS = {
    "apple": ((34, 44, 218, 218, 32), (272, 44, 478, 36), (260, 186, 516, 244, 62), (38, 294, 210), (250, 204, 526, 260, 56)),
    "minimal": ((34, 48, 140, 140, 24), (220, 44, 510, 34), (56, 220, 690, 216, 62), (34, 200, 140), (48, 238, 704, 205, 44)),
    "geek": ((28, 52, 164, 164, 4), (220, 42, 538, 34), (220, 184, 548, 245, 58), (30, 232, 160), (214, 190, 558, 262, 72)),
    "neon": ((36, 54, 188, 188, 94), (250, 44, 502, 36), (244, 188, 532, 240, 64), (38, 260, 184), (236, 190, 544, 260, 80)),
    "forest": ((34, 46, 184, 184, 40), (246, 42, 508, 36), (52, 246, 694, 198, 52), (246, 204, 386), (48, 246, 704, 202, 48)),
    "sunset": ((584, 54, 184, 184, 92), (34, 44, 520, 38), (40, 216, 720, 220, 60), (390, 174, 186), (34, 248, 732, 190, 50)),
    "gundam": ((30, 60, 166, 166, 6), (226, 42, 540, 34), (226, 182, 550, 244, 62), (32, 246, 162), (220, 204, 556, 242, 84)),
    "eve": ((44, 56, 184, 184, 92), (264, 42, 492, 36), (256, 188, 520, 244, 62), (44, 264, 184), (248, 194, 528, 258, 64)),
    "bocchi": ((34, 46, 170, 170, 24), (232, 40, 532, 38), (236, 172, 544, 260, 68), (36, 234, 166), (230, 188, 548, 268, 88)),
    "eva": ((28, 54, 174, 174, 8), (224, 42, 532, 34), (230, 178, 548, 254, 64), (30, 244, 172), (224, 188, 554, 264, 60)),
    "hacker": ((28, 62, 152, 152, 4), (208, 42, 554, 34), (218, 176, 550, 254, 60), (30, 228, 150), (212, 190, 560, 262, 96)),
    "ink": ((34, 48, 184, 184, 14), (242, 42, 516, 36), (244, 178, 532, 252, 64), (36, 246, 180), (238, 196, 538, 254, 52)),
    "tron": ((42, 58, 182, 182, 91), (252, 42, 510, 36), (250, 184, 518, 246, 64), (44, 258, 178), (244, 196, 530, 254, 76)),
    "persona": ((34, 52, 174, 174, 0), (234, 42, 530, 38), (234, 176, 552, 254, 66), (36, 244, 170), (228, 196, 552, 254, 70)),
    "lab": ((36, 50, 178, 178, 12), (240, 42, 524, 36), (242, 182, 534, 244, 60), (38, 244, 176), (236, 200, 540, 250, 58)),
    "nothing": ((44, 68, 160, 160, 80), (234, 42, 530, 34), (234, 180, 548, 246, 64), (46, 248, 158), (230, 202, 548, 248, 66)),
    "mac": ((588, 52, 182, 182, 0), (34, 44, 526, 38), (36, 180, 530, 246, 62), (42, 232, 172), (44, 194, 520, 252, 54)),
    "tactical": ((28, 58, 172, 172, 6), (228, 42, 538, 34), (228, 180, 550, 246, 64), (30, 246, 168), (222, 196, 554, 252, 68)),
}


def apply(screen, theme):
    """原地定制一份新构建的主题音乐屏；未知主题保留通用播放器。"""
    # 音乐屏默认不进入普通轮播，只在检测到真实音乐播放时临时切入。
    screen.setdefault("auto_on_music", True)
    spec = SPECS.get(theme)
    if not spec:
        return screen
    album, info, lyric, progress, visual = spec
    ax, ay, aw, ah, ar = album
    ix, iy, iw, title_size = info
    lx, ly, lw, lh, lsize = lyric
    px, py, pw = progress
    vx, vy, vw, vh, _vb = visual
    vb = 64  # 极光山峦始终使用音频分析器的全部 64 个真实频段
    labels = {"{media_status}": iy, "{media_title}": iy + 30, "{media_artist}": iy + 88, "{media_album}": iy + 128}
    for w in screen.get("widgets", []):
        kind = w.get("type")
        if kind == "album":
            w.update(x=ax, y=ay, w=aw, h=ah, radius=ar)
        elif kind == "lyric":
            w.update(x=lx, y=ly, w=lw, h=lh, size=lsize, color="$text", muted="$muted", show_translation=True)
            w.pop("backdrop", None); w.pop("show_next", None)
        elif kind == "music":
            w.update(style="area", x=vx, y=vy, w=vw, h=vh, bars=vb, gap=2, mirror=False, peaks=False,
                     color="$accent", color2="$accent2", color_react=True, bg="#00000000")
        elif kind == "bar" and w.get("value") == "media_progress":
            w.update(x=px, y=py, w=pw)
        elif kind == "text":
            text = str(w.get("text") or "")
            if text.startswith("{media_position}"):
                w.update(x=px, y=py + 14, w=min(96, pw // 2), h=28)
            elif text.startswith("{media_duration}"):
                tw = min(106, pw // 2)
                w.update(x=px + pw - tw, y=py + 14, w=tw, h=28)
            else:
                for prefix, yy in labels.items():
                    if text.startswith(prefix):
                        w.update(x=ix, y=yy, w=iw)
                        if prefix == "{media_title}":
                            w.update(size=title_size, h=58)
                        break
    return screen
