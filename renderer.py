"""Desenha uma tela (fundo + widgets) em uma imagem PIL.

Cores aceitam "#rrggbb", "#rrggbbaa" ou "$nome" (cor da skin ativa).
Textos aceitam variáveis entre chaves, ex.: "CPU {cpu_percent:.0f}%".
"""
import colorsys
import glob
import io
import math
import os
import re
import string
import threading
import time
import unicodedata
from collections import OrderedDict
from functools import lru_cache

import numpy as np
from PIL import (
    Image,
    ImageChops,
    ImageColor,
    ImageDraw,
    ImageFilter,
    ImageFont,
    ImageOps,
)

import decor
from paths import ASSETS_DIR, DATA_DIR, find_turzx_dir


def _ui_now():
    """前景呼吸光/流光统一 10 帧节拍；显示循环仍按 30 帧统计，但不会每隔一帧重复发送。"""
    return math.floor(time.monotonic() * 10) / 10.0

FONT_DIRS = [os.path.join(DATA_DIR, "fonts"),
             os.path.join(ASSETS_DIR, "fonts"),
             os.path.join(find_turzx_dir(), "fonts"),
             r"C:\Windows\Fonts",
             os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Fonts")]

# 只展示风格差异明显的字体；同一字体的细体、常规、粗体及重复文件不重复列出。
CURATED_FONT_ORDER = [
    "MaShanZheng-Regular.ttf", "LiuJianMaoCao-Regular.ttf", "LongCang-Regular.ttf", "ZhiMangXing-Regular.ttf",
    "ZCOOLKuaiLe-Regular.ttf", "ZCOOLQingKeHuangYou-Regular.ttf", "ZCOOLXiaoWei-Regular.ttf",
    "simkai.ttf", "simfang.ttf", "simhei.ttf", "NotoSerifSC-VF.ttf", "msyh.ttc",
]

CHINESE_PROBE = set("实时显示中文温度功耗占用频率显存内存游戏帧率运行时长天气晴朗湿度风速今日最高低降水概率音乐律动处理器显卡硬盘系统盘已用总量可用卷标当前电脑名称日期星期月份秒分钟小时天")


def _font_file(name):
    for d in FONT_DIRS:
        p = os.path.join(d, name or "")
        if name and os.path.isfile(p):
            return p
    return None


@lru_cache(maxsize=128)
def _font_codepoints(path):
    try:
        from fontTools.ttLib import TTFont
        kwargs = {"lazy": True}
        if path.lower().endswith(".ttc"):
            kwargs["fontNumber"] = 0
        face = TTFont(path, **kwargs)
        try:
            return frozenset((face.getBestCmap() or {}).keys())
        finally:
            face.close()
    except Exception:
        return frozenset()


@lru_cache(maxsize=512)
def supports_chinese(path):
    """字体必须覆盖副屏会用到中文字符，否则不提供给用户选择。"""
    codepoints = _font_codepoints(path)
    return all(ord(ch) in codepoints for ch in CHINESE_PROBE)


def list_fonts():
    names = set()
    for d in FONT_DIRS:
        for ext in ("ttf", "otf", "ttc"):
            names.update(os.path.basename(p) for p in glob.glob(os.path.join(d, f"*.{ext}")))
    return [name for name in CURATED_FONT_ORDER if name in names and supports_chinese(_font_file(name))]


@lru_cache(maxsize=256)
def font(name, size):
    return _load_font(effective_font_name(name), size)


@lru_cache(maxsize=512)
def _load_font(name, size):
    """按名称直接加载字形字体；符号回退字体不需要覆盖整套中文。"""
    p = _font_file(name)
    if p:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            pass
    return ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", size)


def effective_font_name(name):
    p = _font_file(name)
    return name if p and supports_chinese(p) else "msyh.ttc"


@lru_cache(maxsize=512)
def font_has_char(name, char):
    p = _font_file(name)
    if not p or not supports_chinese(p):
        return False
    return ord(char) in _font_codepoints(p)


def normalize_units(text, font_name):
    """保留原文；缺失的符号由实际绘制时的逐字符字体回退补齐。"""
    return text


@lru_cache(maxsize=512)
def font_preview_png(name, text=""):
    sample = " ".join(str(text or "").split())[:36] or "实时显示 温度 123"
    primary = effective_font_name(name or "")
    sample = normalize_units(sample, primary)
    size = 21
    while size > 12 and mixed_text_width(sample, primary, size) > 260:
        size -= 1
    image = Image.new("RGBA", (270, 32), (0, 0, 0, 0))
    _text_in_box(ImageDraw.Draw(image), (4, 0, 262, 32), sample, font(primary, size),
                 (230, 232, 240, 255), "left", "middle", font_name=primary, font_size=size)
    buf = io.BytesIO()
    image.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def color(value, skin, default="#ffffff"):
    value = value or default
    if isinstance(value, str) and value.startswith("$"):
        value = skin.get(value[1:], default)
    try:
        c = ImageColor.getcolor(value, "RGBA")
    except (ValueError, AttributeError):
        c = ImageColor.getcolor(default, "RGBA")
    return c


class _SafeFormatter(string.Formatter):
    def get_value(self, key, args, kwargs):
        return kwargs.get(key, "—")

    def format_field(self, value, spec):
        try:
            return format(value, spec)
        except (ValueError, TypeError):
            return str(value)


_fmt = _SafeFormatter()


def fill_template(text, values):
    try:
        return _fmt.vformat(text or "", (), values)
    except (ValueError, IndexError):
        return text


def _variable_available(key, values):
    """变量没有真实读数时返回 False；0 和 0.0 仍然是有效数值。"""
    if key.startswith("media_") and key != "media_status" and values.get("media_status") in (None, "", "无媒体"):
        return False
    value = values.get(key)
    if value is None:
        return False
    if isinstance(value, str):
        return value.strip() not in ("", "—", "-", "--")
    return True


def template_available(text, values):
    """模板引用的变量全部有值才显示控件；缺任意一项就整体隐藏。"""
    try:
        for _, field, _, _ in _fmt.parse(str(text or "")):
            if field is None:
                continue
            key = field.split(".", 1)[0].split("[", 1)[0]
            if not _variable_available(key, values):
                return False
    except ValueError:
        return True
    return True


def num(values, key):
    try:
        return float(values.get(key, 0) or 0)
    except (TypeError, ValueError):
        return 0.0


def gradient(size, c1, c2, direction):
    w, h = size
    if direction == "horizontal":
        line = Image.linear_gradient("L").rotate(90, expand=True).resize((w, h))
    elif direction == "diagonal":
        big = Image.linear_gradient("L").rotate(45, expand=True)
        line = big.crop((big.width // 4, big.height // 4, big.width * 3 // 4, big.height * 3 // 4)).resize((w, h))
    else:
        line = Image.linear_gradient("L").resize((w, h))
    return Image.composite(Image.new("RGBA", size, c2), Image.new("RGBA", size, c1), line)


# ---------------------------------------------------------------- ícones do tempo

def draw_weather_icon(d, box, kind, col, col2, motion=None):
    """天气矢量图标；主天气控件传入 motion 后太阳呼吸、云朵漂移、雨雪下落、闪电明灭。"""
    x, y, w, h = box
    s = min(w, h)
    cx, cy = x + w / 2, y + h / 2
    an = motion is not None and s >= 34
    drift = (math.sin(motion * 1.15) * s * 0.045) if an else 0.0
    tilt = (math.sin(motion * .72) * .13) if an else 0.0

    def sun(cx, cy, r, animated=False):
        for i in range(8):
            a = i * math.pi / 4 + (tilt if animated else 0.0)
            if animated:
                pulse = 1.0 + .085 * math.sin(motion * 2.3 + i * math.pi / 2)
                inner, outer = r * 1.34, r * 1.78 * pulse
            else:
                inner, outer = r * 1.35, r * 1.8
            d.line([(cx + math.cos(a) * inner, cy + math.sin(a) * inner),
                    (cx + math.cos(a) * outer, cy + math.sin(a) * outer)], fill=col2, width=max(2, int(r / 5)))
        rr = r * (1.0 + .035 * math.sin(motion * 2.0)) if animated else r
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=col2)

    def cloud(cx, cy, r, animated=False):
        if animated:
            cx += drift
        d.ellipse([cx - r * 1.6, cy - r * 0.2, cx - r * 0.2, cy + r * 1.0], fill=col)
        d.ellipse([cx - r * 0.9, cy - r * 0.9, cx + r * 0.7, cy + r * 0.7], fill=col)
        d.ellipse([cx + r * 0.1, cy - r * 0.4, cx + r * 1.6, cy + r * 1.0], fill=col)
        d.rectangle([cx - r * 1.0, cy + r * 0.2, cx + r * 1.0, cy + r * 1.0], fill=col)

    if kind == "sun":
        sun(cx, cy, s * 0.22, an)
    elif kind == "sun_cloud":
        sun(cx - s * 0.12, cy - s * 0.12, s * 0.17, an)
        cloud(cx + s * 0.05, cy + s * 0.05, s * 0.2, an)
    elif kind == "fog":
        for i in range(4):
            yy = cy - s * 0.25 + i * s * 0.16
            shift = (math.sin(motion * .9 + i * 1.35) * s * .10 * (1 if i % 2 == 0 else -1)) if an else 0.0
            span_l = s * (.35 - .035 * (i % 2))
            d.line([(cx - span_l + shift, yy), (cx + span_l + shift, yy)], fill=col, width=max(2, int(s / 18)))
    else:
        cloud(cx, cy - s * 0.1, s * 0.22, an)
        base = cy + s * 0.22
        if kind == "rain":
            for i in range(-1, 2):
                if an:
                    phase = (motion * 1.55 + i * .31) % 1.0
                    start_y = base - s * .03 + phase * s * .16
                    xx = cx + i * s * .18 + drift * .45 - phase * s * .045
                    d.line([(xx, start_y), (xx - s * .043, start_y + s * .085)], fill=col2, width=max(2, int(s / 20)))
                else:
                    xx = cx + i * s * 0.18
                    d.line([(xx, base), (xx - s * 0.06, base + s * 0.18)], fill=col2, width=max(2, int(s / 20)))
        elif kind == "snow":
            for i in range(-1, 2):
                if an:
                    phase = (motion * .46 + i * .29) % 1.0
                    xx = cx + i * s * .18 + math.sin(motion * 1.4 + i * 1.7) * s * .035 + drift * .35
                    yy = base + s * .01 + phase * s * .18
                    rr = s * .04
                    d.ellipse([xx - rr, yy - rr, xx + rr, yy + rr], fill=col2)
                else:
                    xx = cx + i * s * 0.18
                    d.ellipse([xx - s * 0.04, base + s * 0.05, xx + s * 0.04, base + s * 0.13], fill=col2)
        elif kind == "storm":
            bolt = col2
            if an:
                flash = .22 + .78 * max(0.0, math.sin(motion * 7.5)) ** 5
                bolt = col2[:3] + (int(col2[3] * flash),)
            bx = cx + (drift * .22 if an else 0.0)
            d.polygon([(bx, base - s * 0.02), (bx - s * 0.1, base + s * 0.14), (bx, base + s * 0.12),
                       (bx - s * 0.06, base + s * 0.27), (bx + s * 0.1, base + s * 0.08), (bx, base + s * 0.1)],
                      fill=bolt)


# ---------------------------------------------------------------- widgets

FALLBACK_FONT = "msyh.ttc"
# 按顺序寻找真正含有该字符的字体。微软雅黑覆盖中文和常见西文；日文、韩文、
# 西里尔文、希腊文、符号与 Emoji 分别回退到 Windows 的对应字形字体。
FALLBACK_FONTS = (FALLBACK_FONT, "YuGothM.ttc", "malgun.ttf", "seguisym.ttf", "segoeui.ttf",
                  "arial.ttf", "seguiemj.ttf")


@lru_cache(maxsize=1024)
def _font_supports_char(font_name, char):
    """不要求整套中文字库，仅判断指定字体是否含有这个字形。"""
    path = _font_file(font_name)
    return bool(path and ord(char) in _font_codepoints(path))


def _glyph_font(primary, char):
    """为单个字符选择能画出来的字体，优先保留用户选择的字体。"""
    # 变体选择符和零宽连接符本身不占宽度，不应被当成缺字显示成方框。
    code = ord(char)
    is_variation_selector = 0xFE00 <= code <= 0xFE0F or 0xE0100 <= code <= 0xE01EF
    if unicodedata.category(char) == "Cf" or is_variation_selector:
        return None
    for candidate in (primary,) + FALLBACK_FONTS:
        if _font_supports_char(candidate, char):
            return candidate
    return primary  # 所有回退字体都没有的字符仍交给主字体，避免整段文字消失


@lru_cache(maxsize=4096)
def _glyph_runs(font_name, line):
    """把一行文字按实际使用的字体拆成连续片段，供混排和测宽共用。"""
    primary = effective_font_name(font_name)
    runs = []
    for ch in line:
        chosen = _glyph_font(primary, ch)
        if runs and runs[-1][1] == chosen:
            runs[-1] = (runs[-1][0] + ch, chosen)
        else:
            runs.append((ch, chosen))
    return tuple(runs)


def mixed_text_width(text, font_name, size):
    widest = 0.0
    for line in str(text).split("\n"):
        width = 0.0
        for run, chosen in _glyph_runs(font_name, line):
            if chosen:
                width += _load_font(chosen, size).getlength(run)
        widest = max(widest, width)
    return widest


def _draw_mixed_text(d, box, text, fill, align, valign, font_name, size):
    x, y, w, h = box
    lines = []
    gap = max(3, int(size * 0.16))
    for line in str(text).split("\n"):
        runs = []
        for run, chosen in _glyph_runs(font_name, line):
            if not chosen:
                runs.append((run, None, 0.0, (0, 0, 0, 0)))
                continue
            fnt = _load_font(chosen, size)
            width = fnt.getlength(run)
            bb = d.textbbox((0, 0), run, font=fnt, anchor="ls")
            runs.append((run, fnt, width, bb))
        visible = [r for r in runs if r[1] is not None and r[0].strip()]
        if visible:
            top = min(r[3][1] for r in visible)
            bottom = max(r[3][3] for r in visible)
        else:
            ref = font(effective_font_name(font_name), size)
            bb = d.textbbox((0, 0), "国", font=ref, anchor="ls")
            top, bottom = bb[1], bb[3]
        lines.append((runs, sum(r[2] for r in runs), top, bottom))
    total_h = sum(bottom - top for _, _, top, bottom in lines) + gap * max(0, len(lines) - 1)
    cur_y = {"top": y, "middle": y + (h - total_h) / 2, "bottom": y + h - total_h}.get(valign, y + (h - total_h) / 2)
    for runs, line_w, top, bottom in lines:
        start_x = {"left": x, "center": x + (w - line_w) / 2, "right": x + w - line_w}.get(align, x)
        baseline = cur_y - top
        cur_x = start_x
        for run, fnt, width, _ in runs:
            if fnt is not None:
                d.text((cur_x, baseline), run, font=fnt, fill=fill, anchor="ls")
            cur_x += width
        cur_y += (bottom - top) + gap


def _text_in_box(d, box, text, fnt, fill, align, valign="middle", font_name=None, font_size=None):
    if font_name and font_size and any(
            any(chosen != effective_font_name(font_name) for _, chosen in _glyph_runs(font_name, line))
            for line in str(text).split("\n")):
        _draw_mixed_text(d, box, text, fill, align, valign, effective_font_name(font_name), font_size)
        return
    x, y, w, h = box
    l, t, r, b = d.textbbox((0, 0), text, font=fnt)
    tw, th = r - l, b - t
    tx = {"left": x, "center": x + (w - tw) / 2, "right": x + w - tw}.get(align, x) - l
    ty = {"top": y, "middle": y + (h - th) / 2, "bottom": y + h - th}.get(valign, y) - t
    d.text((tx, ty), text, font=fnt, fill=fill)


def w_text(layer, d, wd, box, ctx):
    raw_text = wd.get("text", "")
    if not template_available(raw_text, ctx.values):
        return
    text = fill_template(raw_text, ctx.values)
    fname = effective_font_name(wd.get("font", "msyh.ttc"))
    fsize = int(wd.get("size", 24))
    text = normalize_units(text, fname)
    if wd.get("fit") and "\n" not in text:
        available = max(1.0, float(box[2]) - 2.0)
        while fsize > 10 and mixed_text_width(text, fname, fsize) > available:
            fsize -= 1
    # 实时歌词长短差异很大：只在歌词文本控件内自动收字号，优先保持整句可读、不越过卡片。
    if "{media_lyric" in str(raw_text) and "\n" not in text:
        available = max(1.0, float(box[2]) - 2.0)
        while fsize > 10 and mixed_text_width(text, fname, fsize) > available:
            fsize -= 1
    fnt = font(fname, fsize)
    fill = color(wd.get("color"), ctx.skin, "#ffffff")
    if wd.get("shadow"):
        sx, sy, sw, sh = box
        _text_in_box(d, (sx + 2, sy + 2, sw, sh), text, fnt, color(wd.get("shadow_color"), ctx.skin, "#00000099"),
                     wd.get("align", "left"), wd.get("valign", "middle"), font_name=fname, font_size=fsize)
    _text_in_box(d, box, text, fnt, fill, wd.get("align", "left"), wd.get("valign", "middle"),
                 font_name=fname, font_size=fsize)


@lru_cache(maxsize=48)
def _lyric_apple_layer(w, h, context, fname, size, current_col, muted, show_translation=True):
    """静态歌词纵列（邻句、翻译、投影）与当前句的动态文字精灵分开缓存。"""
    art = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    content = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    margin = 28
    available = max(40, w - margin * 2)

    def fit(text, wanted):
        fs = max(12, int(wanted))
        while fs > 11 and mixed_text_width(text, fname, fs) > available:
            fs -= 1
        return fs

    rows = list(context) if context else []
    if not any(pos == 0 for pos, _, _ in rows):
        return art, (margin, 0, 12, 0)
    current_text = next(text for pos, text, _ in rows if pos == 0)
    # 当前句保持最大字号；超过视口时交给动态精灵横向滚动，不再缩字。
    cur_size = max(12, int(size))
    current_w = mixed_text_width(current_text, fname, cur_size)
    trans = next((tr for pos, _, tr in rows if pos == 0), "")
    has_translation = bool(show_translation and trans)
    # 翻译默认显示时也需要给三行主歌词留出空间：邻句略收小，主歌词保持原字号。
    neighbor_size = max(13, int(round(size * (.64 if has_translation else .74))))
    layout = []
    current_h = int(cur_size * 1.34)
    top = int(h * .24)
    # 固定三行歌词：上一句（已唱、灰色弱化）、当前句（主题色高亮）、下一句。
    prev_rows = [(pos, text) for pos, text, _ in rows if pos < 0]
    upcoming = [(pos, text) for pos, text, _ in rows if pos > 0]
    upcoming = upcoming[:1 if prev_rows else 2]
    if prev_rows:
        prev = prev_rows[-1]
        ph = int(neighbor_size * (1.34 if has_translation else 1.38))
        y_prev = max(6, top - ph)
        layout.append((prev[0], prev[1], neighbor_size, 104, y_prev))
        top = y_prev + ph + 2
    else:
        top = max(7, int(h * .06))
    y = top + current_h + 2
    translation_item = None
    if has_translation:
        tr_size = fit(trans, max(13, int(cur_size * .36)))
        tr_h = int(tr_size * 1.24)
        if y + tr_h <= h - 5:
            translation_item = (trans, tr_size, int(y))
            y += tr_h + 1
    for pos, text in upcoming:
        fs = fit(text, neighbor_size)
        rh = int(fs * (1.32 if has_translation else 1.40))
        if y + rh > h - 5:
            break
        alpha = {1: 214, 2: 164, 3: 124, 4: 92, 5: 68}.get(pos, 58)
        layout.append((pos, text, fs, alpha, y))
        y += rh

    def put(im, text, fs, rgba, yy0):
        box = (margin, yy0, available, int(fs * 1.34))
        _text_in_box(ImageDraw.Draw(im), box, text, font(fname, fs), rgba, "left", "middle",
                     font_name=fname, font_size=fs)

    rgb = current_col[:3]
    # 当前句的投影、强调色文字全部在宽幅动态精灵中随滚动一起移动。
    for pos, text, fs, alpha, yy0 in layout:
        put(shadow, text, fs, (0, 0, 0, 185), yy0 + 2)
    if translation_item:
        put(shadow, translation_item[0], translation_item[1], (0, 0, 0, 190), translation_item[2] + 2)
    art.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(2.2)))
    for pos, text, fs, alpha, yy0 in layout:
        put(content, text, fs, rgb + (alpha,), yy0)
    if translation_item:
        put(content, translation_item[0], translation_item[1], muted[:3] + (220,), translation_item[2])
    art.alpha_composite(content)
    return art, (margin, top, cur_size, current_w)


@lru_cache(maxsize=32)
def _lyric_current_sprites(view_w, h, text, fname, fs, margin, top, accent):
    """当前句的宽幅动态精灵：整行主题强调色、阴影、光晕；长句由视口横向滚动。"""
    text_w = mixed_text_width(text, fname, fs)
    sprite_w = max(view_w, int(math.ceil(text_w + margin * 2 + 4)))

    def make(rgba):
        im = Image.new("RGBA", (sprite_w, h), (0, 0, 0, 0))
        _text_in_box(ImageDraw.Draw(im), (margin, top, max(1, sprite_w - margin * 2), int(fs * 1.38)), text,
                     font(fname, fs), rgba, "left", "middle", font_name=fname, font_size=fs)
        return im
    colored = make(accent[:3] + (255,))
    shadow = make((0, 0, 0, 225)).filter(ImageFilter.GaussianBlur(2.2))
    glow = colored.filter(ImageFilter.GaussianBlur(max(3.2, fs * .18)))
    spans = []
    for i in range(len(text)):
        x0 = margin + mixed_text_width(text[:i], fname, fs)
        x1 = margin + mixed_text_width(text[:i + 1], fname, fs)
        spans.append((max(0, int(math.floor(x0 - 1))), min(sprite_w, int(math.ceil(x1 + 1)))))
    return colored, shadow, glow, tuple(spans), sprite_w, text_w


def _lyric_sung_scroll(overflow, spans, states, text, viewport_w):
    """滚动由已唱字符驱动：唱到新字才把该字推进到视口安全阅读区，暂停则停住。"""
    if overflow <= 0:
        return 0
    visible = [i for i, ch in enumerate(text) if not ch.isspace() and i < len(spans) and i < len(states)]
    if not visible:
        return 0
    sung = sum(max(0.0, min(1.0, float(states[i] or 0.0))) for i in visible)
    if sung <= 0:
        return 0
    whole = int(math.floor(sung))
    fraction = sung - whole
    if whole <= 0:
        boundary = float(spans[visible[0]][1])
    elif whole >= len(visible):
        boundary = float(spans[visible[-1]][1])
    else:
        previous = float(spans[visible[whole - 1]][1])
        upcoming = float(spans[visible[whole]][1])
        boundary = previous + (upcoming - previous) * fraction
    # 当前唱到的字移到视口约 68% 位置后才开始左移；此位置完全由字符进度决定。
    anchor = viewport_w * .68
    return max(0, min(overflow, int(round(boundary - anchor))))


def _lyric_alpha_scaled(image, factor):
    lut = [min(255, int(v * factor)) for v in range(256)]
    out = image.copy()
    out.putalpha(image.getchannel("A").point(lut))
    return out


def w_lyric(layer, d, wd, box, ctx):
    """三行大字歌词：上一句静态弱化保留，当前句整行主题色并随低音轻浮。"""
    current = str(ctx.values.get("media_lyric") or "").strip()
    x, y, w, h = box
    fname = effective_font_name(wd.get("font", "msyhbd.ttc"))
    size = max(14, int(wd.get("size", 36)))
    muted = color(wd.get("muted"), ctx.skin, "#98989F")
    accent = color(wd.get("accent"), ctx.skin, "$accent")
    if not current:
        # 前奏/间奏尚无当前句时，提前以弱化的“即将开始”颜色展示下一句，
        # 到官方时间戳再无缝切换为主题色高亮，避免长前奏看起来像歌词失效。
        preview = str(ctx.values.get("media_lyric_next") or "").strip()
        if not preview:
            return
        intro_tr = str(ctx.values.get("media_lyric_translation") or "").strip()
        current_col = color(wd.get("color"), ctx.skin, "#F5F5F7")
        soft = tuple(int(muted[i] * .54 + current_col[i] * .46) for i in range(3)) + (255,)
        intro_size = size
        while intro_size > 24 and mixed_text_width(preview, fname, intro_size) > max(40, w - 56):
            intro_size -= 1
        art, meta = _lyric_apple_layer(w, h, ((0, preview, intro_tr),), fname, intro_size,
                                       current_col, muted, bool(wd.get("show_translation", True)))
        layer.alpha_composite(art, (x, y))
        if len(meta) != 4:
            return
        margin, top, fs, _text_w = meta
        colored, shadow, _glow, _spans, sprite_w, _width = _lyric_current_sprites(
            w, h, preview, fname, fs, margin, top, soft)
        view = (0, 0, min(w, sprite_w), h)
        layer.alpha_composite(_lyric_alpha_scaled(shadow.crop(view), .62), (x, y + 2))
        layer.alpha_composite(_lyric_alpha_scaled(colored.crop(view), .72), (x, y))
        return
    context = ctx.values.get("_lyric_context")
    if not isinstance(context, (tuple, list)) or not context:
        prev_text = str(ctx.values.get("media_lyric_prev") or "").strip()
        next_text = str(ctx.values.get("media_lyric_next") or "").strip()
        context = tuple(row for row in ((-1, prev_text, "") if prev_text else None, (0, current, ""),
                                        (1, next_text, "") if next_text else None) if row)
    context = tuple((int(pos), str(text), str(tr or "")) for pos, text, tr in context)
    current_col = color(wd.get("color"), ctx.skin, "#F5F5F7")
    art, meta = _lyric_apple_layer(w, h, context, fname, size, current_col, muted, bool(wd.get("show_translation", True)))
    layer.alpha_composite(art, (x, y))
    if len(meta) != 4:
        return
    margin, top, fs, _text_w = meta
    colored, shadow, glow, spans, sprite_w, text_w = _lyric_current_sprites(
        w, h, current, fname, fs, margin, top, accent)
    level = float(ctx.values.get("music_level", 0.0) or 0.0)
    bass = float(ctx.values.get("music_bass", 0.0) or 0.0)
    active = bool(ctx.values.get("music_active")) and level > 0.2
    energy = max(0.0, min(1.0, (level * .45 + bass * .55) / 100.0)) if active else 0.0
    # 音频弹跳/光晕量化到 10 档，避免浮点微抖动让整行大字每个渲染帧都重绘。
    energy = round(energy * 10.0) / 10.0
    # 低音越强，当前句整句最多上浮 2 px；邻句保持静止。
    bounce = -int(round(energy * 2.0))
    # 媒体线程约 5 Hz 采样；渲染端用同一真实位置在 15 Hz 节拍内插值，长句滚动
    # 每约 67 ms 前进一次，不再每 200 ms 整格跳动，也不会 30 fps 放大串口刷新量。
    # 向上取样一个 15 Hz 节拍，平均比真实时间提前约 33 ms，用于抵消采样/传输延迟。
    tick = math.ceil(time.monotonic() * 15.0) / 15.0
    sampled_at = float(ctx.values.get("_media_sampled_at", 0.0) or 0.0)
    position = float(ctx.values.get("media_position_seconds", 0.0) or 0.0)
    duration = float(ctx.values.get("media_duration_seconds", 0.0) or 0.0)
    playing = str(ctx.values.get("media_status") or "") in ("播放中", "正在播放", "Playing")
    if sampled_at > 0 and playing:
        position += max(0.0, min(.30, tick - sampled_at))
    if duration > 0:
        position = min(duration, position)
    window = ctx.values.get("_lyric_line_window") or ()
    runtime_age = None
    if len(window) == 2 and float(window[1]) > float(window[0]) > 0 and sampled_at > 0:
        # 歌词显示时间比真实进度晚 0.10 秒；入场/退场从真正显示换行时开始计时。
        runtime_age = max(0.0, position - float(window[0]) - .10)
    intro = 1.0
    enter_dy = 0
    if runtime_age is not None:
        enter = max(0.0, min(1.0, runtime_age / .42))
        intro = 1.0 - (1.0 - enter) ** 3
        enter_dy = int(round((1.0 - intro) * 12.0))
    char_times = ctx.values.get("_lyric_char_times") or ()
    if len(char_times) == len(current) and len(spans) == len(current):
        char_states = [(-1.0 if start < 0 else max(0.0, min(1.0, (position - start) / max(.06, span))))
                       for start, span in char_times]
    else:
        states = ctx.values.get("_lyric_char_progress") or ()
        if len(states) == len(current) and len(spans) == len(current) and sampled_at <= 0:
            char_states = list(states)
        else:
            window = ctx.values.get("_lyric_line_window") or ()
            if len(window) == 2 and float(window[1]) > float(window[0]) > 0:
                progress = max(0.0, min(1.0, (position - float(window[0])) / (float(window[1]) - float(window[0]))))
            else:
                progress = max(0.0, min(1.0, float(ctx.values.get("_lyric_progress", 0.0) or 0.0)))
            # 无官方逐字时间轴时，按当前句真实时长均匀分配到每个字。
            visible = [i for i, ch in enumerate(current) if not ch.isspace()]
            char_states = [-1.0] * len(current)
            for order, i in enumerate(visible):
                char_states[i] = max(0.0, min(1.0, progress * len(visible) - order))
    overflow = max(0, int(math.ceil(sprite_w - w)))
    scroll_x = _lyric_sung_scroll(overflow, spans, char_states, current, w)
    viewport = (scroll_x, 0, scroll_x + w, h)
    # 阴影与声纹光晕都随已唱位置裁切；新句从下方 12 px 柔和上移淡入。
    base_y = y + bounce + enter_dy
    shadow_view = shadow.crop(viewport)
    if intro < .995:
        shadow_view = _lyric_alpha_scaled(shadow_view, intro)
    layer.alpha_composite(shadow_view, (x, base_y + 2))
    if active and energy > .02:
        layer.alpha_composite(_lyric_alpha_scaled(glow.crop(viewport), (.16 + energy * .62) * intro), (x, base_y))
    # 整句统一使用主题强调色高亮，不做逐字变色或逐字位置动画。
    white_view = colored.crop(viewport)
    if intro < .995:
        white_view = _lyric_alpha_scaled(white_view, intro)
    layer.alpha_composite(white_view, (x, base_y))


@lru_cache(maxsize=18)
def _album_layer(path, mtime, w, h, radius, accent, accent2):
    """专辑封面：真实网易云封面优先；缺图时用当前主题色生成唱片式封面。"""
    art = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    inset = max(5, min(w, h) // 28)
    iw, ih = max(1, w - inset * 2), max(1, h - inset * 2)
    radius = max(0, min(int(radius), min(iw, ih) // 2))
    shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([inset + 1, inset + 5, w - inset - 2, h - inset + 3], radius=radius, fill=(0, 0, 0, 155))
    art.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(max(4, inset * .8))))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(glow).rounded_rectangle([inset, inset, w - inset - 1, h - inset - 1], radius=radius,
                                           outline=accent[:3] + (100,), width=2)
    art.alpha_composite(glow.filter(ImageFilter.GaussianBlur(4)))
    cover = None
    if path:
        try:
            cover = ImageOps.fit(Image.open(path).convert("RGB"), (iw, ih), Image.Resampling.LANCZOS)
        except Exception:
            cover = None
    if cover is None:
        cover = gradient((iw, ih), accent[:3] + (255,), accent2[:3] + (255,), "diagonal").convert("RGB")
        cd = ImageDraw.Draw(cover, "RGBA")
        cx, cy, rr = iw * .5, ih * .5, min(iw, ih) * .31
        cd.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=(8, 10, 18, 95), outline=(255, 255, 255, 95), width=max(1, iw // 100))
        cd.ellipse([cx - rr * .32, cy - rr * .32, cx + rr * .32, cy + rr * .32], fill=accent[:3] + (235,))
        cd.ellipse([cx - rr * .07, cy - rr * .07, cx + rr * .07, cy + rr * .07], fill=(8, 10, 18, 220))
        for k in range(3):
            rh = rr * (.55 + k * .14)
            cd.arc([cx - rh, cy - rh, cx + rh, cy + rh], 200 + k * 18, 338 - k * 8, fill=(255, 255, 255, 58 - k * 10), width=max(1, iw // 120))
    mask = Image.new("L", (iw, ih), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, iw - 1, ih - 1], radius=radius, fill=255)
    cover = cover.convert("RGBA")
    cover.putalpha(mask)
    art.alpha_composite(cover, (inset, inset))
    ImageDraw.Draw(art).rounded_rectangle([inset, inset, w - inset - 1, h - inset - 1], radius=radius,
                                           outline=(255, 255, 255, 72), width=1)
    return art


def w_album(layer, d, wd, box, ctx):
    if not str(ctx.values.get("media_title") or "").strip():
        return
    x, y, w, h = box
    path = str(ctx.values.get("_album_artwork") or "")
    mtime = 0
    if path:
        try:
            mtime = os.stat(path).st_mtime_ns
        except OSError:
            path, mtime = "", 0
    # 竖屏自动重排可能把控件框拉成长条；封面始终保持正方形并在框内居中。
    side = min(w, h)
    art = _album_layer(path, mtime, side, side, int(wd.get("radius", 26)), color(wd.get("accent"), ctx.skin, "$accent"),
                       color(wd.get("accent2"), ctx.skin, "$accent2"))
    layer.alpha_composite(art, (x + (w - side) // 2, y + (h - side) // 2))


def w_panel(layer, d, wd, box, ctx):
    x, y, w, h = box
    fill = color(wd.get("fill"), ctx.skin, "#00000066")
    requested = int(wd.get("radius", 16))
    # 参考现代仪表卡：大块数据卡统一使用柔和的大圆角；细小分隔线、标签条保持原形。
    radius = max(requested, 22 if h >= 100 else 18) if w >= 90 and h >= 54 else requested
    d.rounded_rectangle([x, y, x + w - 1, y + h - 1], radius=radius,
                        fill=fill,
                        outline=color(wd.get("outline"), ctx.skin, "#00000000") if wd.get("outline") else None,
                        width=int(wd.get("outline_width", 2)))
    # 卡片不是死板的静态色块：主题色小光点沿顶边缓慢巡游并呼吸，只改变几个像素。
    radius = max(0, radius)
    if w >= 76 and h >= 42 and not wd.get("no_motion"):
        accent = color("$accent", ctx.skin, "#7dd3fc")
        if sum(abs(accent[i] - fill[i]) for i in range(3)) < 55:  # 深色同色底时改用浅色状态光
            accent = color("$text", ctx.skin, "#ffffff")
        now = _ui_now(); span = max(1, w - radius * 2 - 8)
        px = x + radius + 4 + ((now * 46 + (x * .7 + y * .3)) % span)
        pulse = .55 + .45 * math.sin(now * 3.4 + y * .05)
        for rr, factor in ((4, .16), (2, .62), (1, 1.0)):
            a = max(0, min(255, int(accent[3] * factor * pulse)))
            if a > 2:
                d.ellipse([px - rr, y + 1 - rr, px + rr, y + 1 + rr], fill=accent[:3] + (a,))


def _frac(wd, ctx):
    try:
        lo = float(wd.get("min", 0))
    except (TypeError, ValueError):
        lo = 0.0
    if not math.isfinite(lo):
        lo = 0.0
    maximum = wd.get("max", 100)
    current = num(ctx.values, wd.get("value", "cpu_percent"))
    if not math.isfinite(current):
        current = lo
    if str(maximum).lower() == "auto":
        history = []
        for value in ctx.history.get(wd.get("value", "cpu_percent"), ()):
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if math.isfinite(number):
                history.append(number)
        hi = max([current] + history + [lo + 1])
    else:
        try:
            hi = float(maximum)
        except (TypeError, ValueError):
            hi = 100.0
        if not math.isfinite(hi) or hi <= lo:
            hi = lo + 100.0
    return max(0.0, min(1.0, (current - lo) / ((hi - lo) or 1)))


def _value_color(wd, ctx, frac):
    """Muda para a cor de alerta acima do limite configurado."""
    warn = wd.get("warn_at")
    if warn not in (None, ""):
        try:
            threshold = float(warn)
        except (TypeError, ValueError):
            threshold = math.inf
        if math.isfinite(threshold) and frac * 100 >= threshold:
            return color(wd.get("warn_color"), ctx.skin, "$warn" if "warn" in ctx.skin else "#ff4040")
    return color(wd.get("color"), ctx.skin, "#00d0ff")


def w_bar(layer, d, wd, box, ctx):
    if wd.get("value") and not _variable_available(wd["value"], ctx.values):
        return
    x, y, w, h = box
    f = _frac(wd, ctx)
    r = int(wd.get("radius", min(w, h) // 2))
    d.rounded_rectangle([x, y, x + w - 1, y + h - 1], radius=r, fill=color(wd.get("bg"), ctx.skin, "#ffffff22"))
    # 10% 刻度让长进度条更容易估读；刻度只落在轨道内，不压缩任何原布局。
    if not wd.get("vertical") and w >= 80:
        tick = (255, 255, 255, 24)
        for step in range(1, 10):
            tx = x + int(round((w - 1) * step / 10))
            d.line([(tx, y + max(1, h // 4)), (tx, y + h - 1 - max(1, h // 4))], fill=tick, width=1)
    bar_label = str(wd.get("label") or "").strip()
    if bar_label:
        fsize = max(9, min(12, int(wd.get("label_size", 10))))
        _graph_caption(d, wd, x, max(0, y - fsize - 6), w, fsize, bar_label, color(wd.get("color"), ctx.skin, "#00d0ff"), ctx)
    if f <= 0:
        return
    col = _value_color(wd, ctx, f)
    now = _ui_now()
    if wd.get("vertical"):
        fh = max(int(h * f), min(w, 2 * r))
        d.rounded_rectangle([x, y + h - fh, x + w - 1, y + h - 1], radius=r, fill=col)
        if fh > 7:
            py = y + h - 1 - ((now * 34) % max(1, fh - 3)); d.line([(x + 2, py), (x + w - 3, py)], fill=(255, 255, 255, 66), width=1)
    else:
        fw = max(int(w * f), min(h, 2 * r))
        d.rounded_rectangle([x, y, x + fw - 1, y + h - 1], radius=r, fill=col)
        if fw > 8 and h >= 6:
            d.line([(x + r + 1, y + 1), (x + fw - r - 2, y + 1)], fill=col[:3] + (min(255, int(col[3]) + 28),), width=1)
        if fw > 10:
            px = x + 2 + ((now * 58) % max(1, fw - 4)); d.line([(px, y + 1), (px, y + h - 2)], fill=(255, 255, 255, 62), width=1)


def w_gauge(layer, d, wd, box, ctx):
    if wd.get("value") and not _variable_available(wd["value"], ctx.values):
        return
    x, y, w, h = box
    s = min(w, h)
    bx, by = x + (w - s) / 2, y + (h - s) / 2
    th = int(wd.get("thickness", max(6, s // 10)))
    start, sweep = 135, 270
    f = _frac(wd, ctx)
    rect = [bx + th / 2, by + th / 2, bx + s - th / 2, by + s - th / 2]
    d.arc(rect, start, start + sweep, fill=color(wd.get("bg"), ctx.skin, "#ffffff22"), width=th)
    if f > 0:
        d.arc(rect, start, start + sweep * f, fill=_value_color(wd, ctx, f), width=th)
        # 仪表读数端点的实时呼吸光点，指针变化时自然跟随。
        now = _ui_now(); angle = math.radians(start + sweep * f); cxr, cyr = bx + s / 2, by + s / 2; rad = max(1, (s - th) / 2)
        px, py = cxr + rad * math.cos(angle), cyr + rad * math.sin(angle); gc = _value_color(wd, ctx, f)
        pulse = .62 + .38 * math.sin(now * 4.4)
        for rr, alpha in ((th * .62, .16), (max(2, th * .28), .30)):
            d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=gc[:3] + (int(gc[3] * alpha * pulse),))
        cr = max(1.4, min(3.2, th * .16)); d.ellipse([px - cr, py - cr, px + cr, py + cr], fill=gc[:3] + (int(min(255, gc[3] * (.68 + .32 * pulse)),),))
    if wd.get("show_value", True):
        raw = wd.get("text") or "{%s:.0f}%s" % (wd.get("value", "cpu_percent"), wd.get("unit", "%"))
        if template_available(raw, ctx.values):
            txt = fill_template(raw, ctx.values)
            fname = effective_font_name(wd.get("font", "msyhbd.ttc"))
            fsize = int(wd.get("size", s // 4))
            txt = normalize_units(txt, fname)
            fnt = font(fname, fsize)
            _text_in_box(d, (bx, by, s, s), txt, fnt, color(wd.get("text_color"), ctx.skin, "#ffffff"), "center",
                         font_name=fname, font_size=fsize)
    if wd.get("label"):
        if template_available(wd["label"], ctx.values):
            fname = effective_font_name(wd.get("font", "msyhbd.ttc"))
            lsize = max(10, int(wd.get("size", s // 4)) // 2)
            fnt = font(fname, lsize)
            _text_in_box(d, (bx, by + s * 0.62, s, s * 0.3), fill_template(wd["label"], ctx.values), fnt,
                         color(wd.get("label_color"), ctx.skin, "#ffffffaa"), "center",
                         font_name=fname, font_size=lsize)


def w_graph(layer, d, wd, box, ctx):
    if wd.get("value") and not _variable_available(wd["value"], ctx.values):
        return
    x, y, w, h = box
    data = list(ctx.history.get(wd.get("value", "cpu_percent"), []))
    col = color(wd.get("color"), ctx.skin, "#00d0ff")
    if wd.get("bg"):
        d.rounded_rectangle([x, y, x + w - 1, y + h - 1], radius=int(wd.get("radius", 8)),
                            fill=color(wd.get("bg"), ctx.skin, "#ffffff11"))
    label_setting = wd.get("label", True)
    if label_setting is False or wd.get("_hide_auto_caption"):
        caption = ""
    elif isinstance(label_setting, str) and label_setting:
        caption = label_setting
    else:
        caption = VALUE_CAPTIONS.get(wd.get("value"), "")
    fsize = max(9, min(12, h // 4))
    # 较高的走势图在上方留出标题带；紧凑型迷你曲线让标题浮在顶部，保留完整波形高度。
    header_h = fsize + 4 if h >= 40 and caption else 0
    plot_y, plot_h = y + header_h, max(1, h - header_h)
    # 主题中性网格让曲线读数更有参照，不改变各主题的强调色。
    if plot_h >= 18 and len(data) >= 2:
        for fraction in (.25, .5, .75):
            gy = plot_y + int(round((plot_h - 1) * fraction))
            d.line([(x + 3, gy), (x + w - 4, gy)], fill=col[:3] + (max(10, int(col[3] * .09)),), width=1)
    if len(data) < 2:
        _graph_caption(d, wd, x, y, w, fsize, caption, col, ctx)
        return
    lo = float(wd.get("min", 0))
    hi = float(wd["max"]) if wd.get("max") not in (None, "", "auto") else max(max(data), lo + 1)
    pts = [(x + i * (w - 1) / (len(data) - 1), plot_y + plot_h - 1 - (max(lo, min(hi, v)) - lo) / ((hi - lo) or 1) * (plot_h - 1))
           for i, v in enumerate(data)]
    if wd.get("fill", True):
        # 分层面积：外层轻雾、内层柔和填充，底部保留细基线。
        bottom = plot_y + plot_h - 1
        d.polygon(pts + [(x + w - 1, bottom), (x, bottom)], fill=col[:3] + (max(14, int(col[3] * .22)),))
        mid = [(px, (py + bottom) / 2 + (py - bottom) * .10) for px, py in pts]
        d.polygon(mid + [(x + w - 1, bottom), (x, bottom)], fill=col[:3] + (max(10, int(col[3] * .13)),))
        d.line([(x, bottom), (x + w - 1, bottom)], fill=col[:3] + (max(18, int(col[3] * .30)),), width=1)
    thick = int(wd.get("thickness", 2))
    d.line(pts, fill=col[:3] + (max(18, int(col[3] * .24)),), width=thick + 4, joint="curve")
    d.line(pts, fill=col[:3] + (int(col[3] * .72),), width=thick + 1, joint="curve")
    d.line(pts, fill=col, width=thick, joint="curve")
    # 最新读数端点持续呼吸，让曲线不仅在数据变化时才有反馈。
    ex, ey = pts[-1]; now = _ui_now(); pulse = .58 + .42 * math.sin(now * 4.0)
    rr = max(2.2, min(4.0, float(thick) + 1.4)); halo = rr * 2.1
    d.ellipse([ex - halo, ey - halo, ex + halo, ey + halo], fill=col[:3] + (int(col[3] * .16 * pulse),))
    d.ellipse([ex - rr - 1, ey - rr - 1, ex + rr + 1, ey + rr + 1], fill=(245, 248, 255, 215))
    d.ellipse([ex - rr + .5, ey - rr + .5, ex + rr - .5, ey + rr - .5], fill=col[:3] + (int(col[3] * (.72 + .28 * pulse)),))
    _graph_caption(d, wd, x, y, w, fsize, caption, col, ctx)


def _graph_caption(d, wd, x, y, w, fsize, caption, col, ctx):
    """在走势图顶部绘制指标名称；标题带背景确保小尺寸迷你曲线仍清晰可读。"""
    if not caption:
        return
    fname = wd.get("font") or ctx.skin.get("font_num") or "msyhbd.ttc"
    if isinstance(fname, str) and fname.startswith("$"):
        fname = ctx.skin.get(fname[1:]) or FONT_DEFAULTS.get("font_num", "msyhbd.ttc")
    fname = effective_font_name(fname)
    tw = mixed_text_width(caption, fname, fsize)
    pill = [x + 3, y + 2, min(x + w - 3, x + 12 + tw), y + fsize + 4]
    if pill[2] <= pill[0] or pill[3] <= pill[1]:
        return
    base = color("$panel", ctx.skin, "#101820")
    d.rounded_rectangle(pill, radius=max(2, fsize // 3), fill=base[:3] + (205,))
    d.rounded_rectangle([pill[0] + 2, pill[1] + 2, pill[0] + 3, pill[3] - 2], radius=1, fill=col[:3] + (235,))
    _text_in_box(d, (pill[0] + 6, pill[1], pill[2] - pill[0] - 7, pill[3] - pill[1]), caption,
                 font(fname, fsize), col[:3] + (255,), "left", "middle", font_name=fname, font_size=fsize)


def w_media(layer, d, wd, box, ctx):
    x, y, w, h = box
    frame = ctx.media.get(wd.get("file"), (w, h), wd.get("fit", "cover"), int(wd.get("fps", 10)),
                          float(wd.get("speed", 1)))
    if frame is None:
        if ctx.preview:  # na tela física um espaço vazio fica invisível
            d.rectangle([x, y, x + w - 1, y + h - 1], outline="#ffffff55", width=2)
            _text_in_box(d, box, wd.get("placeholder") or "无媒体", font("msyh.ttc", 16), "#ffffff88",
                         "center")
        return
    r = int(wd.get("radius", 0))
    mask = frame.getchannel("A")
    if r:
        rm = Image.new("L", (w, h), 0)
        ImageDraw.Draw(rm).rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=255)
        mask = Image.composite(mask, rm, rm)
    op = float(wd.get("opacity", 1))
    if op < 1:
        mask = mask.point(lambda v: int(v * op))
    layer.paste(frame, (x, y), mask)


def w_weather_icon(layer, d, wd, box, ctx):
    draw_weather_icon(d, box, ctx.values.get("weather_icon", "cloud"),
                      color(wd.get("color"), ctx.skin, "#e0e6ff"), color(wd.get("color2"), ctx.skin, "#ffcc33"),
                      math.floor(time.monotonic() * 12) / 12)


def w_forecast(layer, d, wd, box, ctx):
    x, y, w, h = box
    days = ctx.forecast[: int(wd.get("days", 5))]
    if not days:
        return
    cw = w / len(days)
    fname = effective_font_name(wd.get("font", "msyhbd.ttc"))
    fsize = int(wd.get("size", 18))
    fnt = font(fname, fsize)
    tc = color(wd.get("color"), ctx.skin, "#ffffff")
    mc = color(wd.get("muted"), ctx.skin, "#ffffff99")
    for i, day in enumerate(days):
        cx = x + i * cw
        _text_in_box(d, (cx, y, cw, h * 0.2), day["day"], fnt, tc, "center",
                     font_name=fname, font_size=fsize)
        draw_weather_icon(d, (int(cx), int(y + h * 0.2), int(cw), int(h * 0.5)), day["icon"],
                          color(wd.get("icon_color"), ctx.skin, "#e0e6ff"),
                          color(wd.get("icon_color2"), ctx.skin, "#ffcc33"))
        _text_in_box(d, (cx, y + h * 0.72, cw, h * 0.28), f'{day["max"]}° / {day["min"]}°', fnt, mc, "center",
                     font_name=fname, font_size=fsize)


def w_deco(layer, d, wd, box, ctx):
    fn = decor.DECOS.get(wd.get("style", "rays"))
    if fn:
        x, y, w, h = box
        sub = Image.new("RGBA", (w, h), (0, 0, 0, 0))  # recorta o desenho na caixa do widget
        fn(sub, ImageDraw.Draw(sub), (0, 0, w, h), color(wd.get("color"), ctx.skin, "#ffffff33"),
           color(wd.get("color2"), ctx.skin, "#ffffff11"), wd)
        op = float(wd.get("opacity", 1))
        if op < 1:
            sub.putalpha(sub.getchannel("A").point(lambda v: int(v * op)))
        layer.alpha_composite(sub, (max(0, x), max(0, y)), (max(0, -x), max(0, -y)))


def w_vector(layer, d, wd, box, ctx):
    """独立前景矢量插画控件：透明底、可任意拖放缩放，不依赖皮肤装饰层。"""
    wd = dict(wd, _vector_widget=True)
    w_deco(layer, d, wd, box, ctx)


def w_brand(layer, d, wd, box, ctx):
    """Selo do fabricante (AMD/NVIDIA/Intel) e, opcionalmente, o nome da peça ao lado."""
    x, y, w, h = box
    dev = wd.get("device", "cpu")
    vendor = ctx.values.get(f"{dev}_vendor", "")
    dark = decor.is_dark(ctx.skin)
    if not wd.get("show_name", True):
        decor.draw_brand_badge(layer, d, box, vendor, font, wd.get("style", "badge"), dark)
        return
    lw = int(min(w * 0.42, h * 2.6))
    lw, lh = decor.draw_brand_badge(layer, d, (x, y, lw, h), vendor, font, wd.get("style", "badge"), dark)
    lh = int(lh * 0.62)
    name = str(ctx.values.get(f"{dev}_name" if not wd.get("full_name") else f"{dev}_name_full", ""))
    gap = int(h * 0.3)
    avail = w - lw - gap
    fname = effective_font_name(wd.get("font", "msyhbd.ttc"))
    if wd.get("size"):
        size = int(wd["size"])
    else:  # automático: letras maiúsculas da mesma altura do logo, sem passar da largura disponível
        ref = font(fname, 100)
        l, t, r, b = d.textbbox((0, 0), "H", font=ref)
        size = max(8, int(100 * lh / max(1, b - t)))
        while size > 8:
            if mixed_text_width(name, fname, size) <= avail:
                break
            size -= 1
    _text_in_box(d, (x + lw + gap, y, avail, h), name, font(fname, size),
                 color(wd.get("color"), ctx.skin, "#ffffff"), "left", font_name=fname, font_size=size)

def w_drives(layer, d, wd, box, ctx):
    """Lista as unidades de disco com barra de uso."""
    x, y, w, h = box
    only = [s.strip().upper() for s in str(wd.get("letters", "")).split(",") if s.strip()]
    drives = [dr for dr in ctx.drives if not only or dr["letter"] in only][: int(wd.get("max", 6))]
    if not drives:
        return
    rh = h / len(drives)
    fname = effective_font_name(wd.get("font", "msyhbd.ttc"))
    fsize = int(wd.get("size", max(10, min(22, rh * 0.38))))
    fnt = font(fname, fsize)
    tc = color(wd.get("color"), ctx.skin, "#ffffff")
    mc = color(wd.get("muted"), ctx.skin, "#ffffffaa")
    warn = float(wd.get("warn_at", 90))
    for i, dr in enumerate(drives):
        ry = y + i * rh
        label = f'{dr["letter"]}:' + (f' {dr["label"]}' if dr["label"] and wd.get("show_label", True) else "")
        _text_in_box(d, (x, ry, w * 0.55, rh * 0.55), label, fnt, tc, "left",
                     font_name=fname, font_size=fsize)
        _text_in_box(d, (x + w * 0.45, ry, w * 0.55, rh * 0.55), f'{dr["free"]} GB 可用 / 共 {dr["total"]} GB', fnt, mc,
                     "right", font_name=fname, font_size=fsize)
        bh = max(4, int(rh * 0.18))
        by = int(ry + rh * 0.62)
        bar_radius = max(1, bh // 5)
        d.rounded_rectangle([x, by, x + w - 1, by + bh], radius=bar_radius, fill=color(wd.get("bg"), ctx.skin, "#ffffff22"))
        fw = int(w * dr["percent"] / 100)
        if fw > bh:
            col = color(wd.get("warn_color"), ctx.skin, "#ff4040") if dr["percent"] >= warn else \
                color(wd.get("bar"), ctx.skin, "#00d0ff")
            d.rounded_rectangle([x, by, x + fw, by + bh], radius=bar_radius, fill=col)


MUSIC_STYLES = ("bars", "blocks", "dots", "wave", "area")
# 大面积控件使用稳定的内部填充与高帧率绘制，保留动态颜色、轮廓、峰值和形状。
MUSIC_LARGE_PIXELS = 90000
MUSIC_ULTRA_PIXELS = 180000


def _music_mix(a, b, t, alpha=255):
    t = max(0.0, min(1.0, float(t)))
    return tuple(int(round(a[i] * (1 - t) + b[i] * t)) for i in range(3)) + (int(alpha),)


def _music_lighten(c, t, alpha=255):
    return tuple(int(round(c[i] * (1 - t) + 255 * t)) for i in range(3)) + (int(alpha),)


def _music_reactive_colors(values, c1, c2):
    """用实时音量、低中高音驱动渐变两端：低音偏暖绿、高音偏紫红，声小时减弱。"""
    def norm(key):
        try:
            return max(0.0, min(1.0, float(values.get(key, 0) or 0) / 100.0))
        except (TypeError, ValueError):
            return 0.0

    level, bass, mid, treble = (norm(k) for k in ("music_level", "music_bass", "music_mid", "music_treble"))
    energy = level ** 0.65

    def rotate(base, shift, sat_add, val_scale):
        r, g, b = (v / 255.0 for v in base[:3])
        h, s, v = colorsys.rgb_to_hsv(r, g, b)
        rr, gg, bb = colorsys.hsv_to_rgb((h + shift) % 1.0, max(0.0, min(1.0, s + sat_add)), max(0.03, min(1.0, v * val_scale)))
        return tuple(int(round(x * 255)) for x in (rr, gg, bb)) + (base[3] if len(base) > 3 else 255,)

    shift_start = -energy * (0.11 + 0.18 * bass + 0.09 * mid + 0.05 * level)
    shift_end = energy * (0.10 + 0.17 * treble + 0.10 * mid + 0.05 * level)
    value_scale = 0.78 + 0.22 * energy
    return rotate(c1, shift_start, 0.18 * energy, value_scale), rotate(c2, shift_end, 0.38 * energy, value_scale)


def _music_resample(source, count):
    source = list(source or ())
    if not source:
        return [0.0] * count
    if len(source) == count:
        return [max(0.0, min(1.0, float(v))) for v in source]
    out = []
    for i in range(count):
        a = int(i * len(source) / count)
        b = max(a + 1, int((i + 1) * len(source) / count))
        out.append(max(0.0, min(1.0, max(float(v) for v in source[a:b]))))
    return out


def _music_sample_pairs(bands, peaks, count, mirror):
    """采样频段与对应峰值，保持原始频段顺序。"""
    levels = _music_resample(bands, count)
    peak_values = _music_resample(peaks, count)
    return levels, peak_values


def _music_wave_pairs(bands, peaks, count, mirror):
    """返回从左到右的频段与峰值曲线；镜像时低频在中心，高频分布在两侧。"""
    if mirror:
        half = max(2, count // 2)
        levels, peak_values = _music_sample_pairs(bands, peaks, half, True)
        return list(reversed(levels)) + levels, list(reversed(peak_values)) + peak_values
    levels, peak_values = _music_sample_pairs(bands, peaks, count, mirror)
    return levels, peak_values


def _music_smooth(values, steps=4):
    """Catmull-Rom 插值，让只有 32 个频段的曲线也保持圆润。"""
    if len(values) < 2:
        return list(values)
    out = []
    last = len(values) - 1
    for i in range(last):
        p0, p1, p2, p3 = values[max(i - 1, 0)], values[i], values[i + 1], values[min(i + 2, last)]
        for s in range(steps):
            t = s / steps
            out.append(max(0.0, min(1.0, 0.5 * (2 * p1 + (-p0 + p2) * t +
                                                   (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t +
                                                   (-p0 + 3 * p1 - 3 * p2 + p3) * t * t * t))))
    out.append(max(0.0, min(1.0, values[-1])))
    return out


def _music_bars(d, box, bars, gap, mirror, bands, peaks, c1, c2, show_peaks, tip_c1=None, tip_c2=None, tip_h=0):
    """经典圆角频谱柱（保留旧版算法和默认外观）。"""
    x, y, w, h = box
    count = bars // 2 if mirror else bars
    levels, peak_values = _music_sample_pairs(bands, peaks, count, mirror)
    usable_w = w - gap * (bars - 1)
    bw = usable_w / bars
    bottom = y + h - 1
    min_h = max(2, int(h * 0.07))
    span = max(1, h - min_h)
    for k in range(count):
        level, peak = levels[k], peak_values[k]
        positions = (bars // 2 - 1 - k, bars // 2 + k) if mirror else (k,)
        for pos in positions:
            if pos < 0 or pos >= bars:
                continue
            x0 = int(round(x + pos * (bw + gap)))
            x1 = max(x0, int(round(x + pos * (bw + gap) + bw)) - 1)
            bh = min_h + int(round(span * level))
            fill = _music_mix(c1, c2, pos / max(1, bars - 1))
            radius = max(1, min(bh // 2, max(1, int(bw) // 2)))
            d.rounded_rectangle([x0, bottom - bh + 1, x1, bottom], radius=radius, fill=fill)
            if tip_h and tip_c1 is not None and bh > 1:
                # 大面积柱状图：主体保持稳定，顶部发光帽随音量实时渐变，避免整根柱重传。
                cap_h = min(bh, tip_h)
                cap = _music_mix(tip_c1, tip_c2, pos / max(1, bars - 1))
                cap_radius = max(1, min(cap_h // 2, max(1, int(bw) // 2), 3))
                d.rounded_rectangle([x0, bottom - bh + 1, x1, bottom - bh + cap_h], radius=cap_radius, fill=cap)
            if show_peaks and peak > 0.035:
                py = bottom - min_h - int(round(span * peak)) - 3
                py = max(y, min(bottom, py))
                peak_c1, peak_c2 = (tip_c1, tip_c2) if tip_c1 is not None else (c1, c2)
                cap = _music_mix(_music_mix(peak_c1, peak_c2, pos / max(1, bars - 1)), (255, 255, 255, 255), 0.35)
                d.rounded_rectangle([x0, py, x1, py + 1], radius=1, fill=cap)


def _music_matrix(w, h, bars, gap, mirror, bands, peaks, c1, c2, show_peaks, dots=False,
                  static_c1=None, static_c2=None, large=False):
    """LED 方块和圆形点阵两种分段均衡器。"""
    static_c1, static_c2 = static_c1 or c1, static_c2 or c2
    art = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ad = ImageDraw.Draw(art)
    count = bars // 2 if mirror else bars
    levels, peak_values = _music_sample_pairs(bands, peaks, count, mirror)
    usable_w = max(1, w - gap * (bars - 1))
    bw = usable_w / bars
    if dots:
        cell = max(2, min(6, int(round(bw * 0.72))))
        cell_gap = max(1, cell // 3)
    else:
        cell = max(2, min(6, int(h / 12)))
        cell_gap = 1 if cell <= 4 else 2
    pitch = cell + cell_gap
    rows = max(1, int((h + cell_gap) / pitch))
    for k in range(count):
        level, peak = levels[k], peak_values[k]
        lit = max(1, min(rows, int(round(level * (rows - 1))) + 1))
        peak_row = max(0, min(rows - 1, int(round(peak * (rows - 1)))))
        positions = (bars // 2 - 1 - k, bars // 2 + k) if mirror else (k,)
        for pos in positions:
            if pos < 0 or pos >= bars:
                continue
            cx = pos * (bw + gap) + bw / 2
            color_t = pos / max(1, bars - 1)
            base = _music_mix(static_c1, static_c2, color_t)
            accent = _music_mix(c1, c2, color_t)
            dim = base[:3] + (22,)
            for row in range(rows):
                bottom_y = h - 1 - row * pitch
                top_y = bottom_y - cell + 1
                if top_y < 0:
                    continue
                if dots:
                    box = [cx - cell / 2, bottom_y - cell + 1, cx + cell / 2 - 1, bottom_y]
                    if row < lit:
                        # 点阵点亮后再向两端略微压暗，更像 LED 灯珠。
                        ad.ellipse(box, fill=accent if large and row == lit - 1 else base)
                    elif row == 0:
                        ad.ellipse(box, fill=dim)
                else:
                    x0 = int(round(pos * (bw + gap)))
                    x1 = max(x0, int(round(pos * (bw + gap) + bw)) - 1)
                    box = [x0, top_y, x1, bottom_y]
                    radius = min(2, max(1, cell // 3))
                    if row < lit:
                        ad.rounded_rectangle(box, radius=radius, fill=accent if large and row == lit - 1 else base)
                    else:
                        ad.rounded_rectangle(box, radius=radius, fill=dim)
            if show_peaks and peak > 0.035:
                bottom_y = h - 1 - peak_row * pitch
                top_y = bottom_y - cell + 1
                if top_y < 0:
                    continue
                cap = _music_lighten(accent if large else base, 0.58)
                if dots:
                    ad.ellipse([cx - cell / 2, bottom_y - cell + 1, cx + cell / 2 - 1, bottom_y], fill=cap)
                else:
                    x0 = int(round(pos * (bw + gap)))
                    x1 = max(x0, int(round(pos * (bw + gap) + bw)) - 1)
                    ad.rounded_rectangle([x0, top_y, x1, bottom_y], radius=min(2, max(1, cell // 3)), fill=cap)
    return art


@lru_cache(maxsize=32)
def _music_matrix_assets(w, h, bars, gap, dots, static_c1, static_c2):
    """Cache the unchanging LED grid: every dim cell plus the rounded cell mask."""
    usable_w = max(1, w - gap * (bars - 1))
    bw = usable_w / bars
    if dots:
        cell = max(2, min(6, int(round(bw * 0.72))))
        cell_gap = max(1, cell // 3)
    else:
        cell = max(2, min(6, int(h / 12)))
        cell_gap = 1 if cell <= 4 else 2
    pitch = cell + cell_gap
    rows = max(1, int((h + cell_gap) / pitch))
    all_mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(all_mask)
    dim = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dim)
    for pos in range(bars):
        cx = pos * (bw + gap) + bw / 2
        base = _music_mix(static_c1, static_c2, pos / max(1, bars - 1))
        dim_color = base[:3] + (22,)
        x0 = int(round(pos * (bw + gap)))
        x1 = max(x0, int(round(pos * (bw + gap) + bw)) - 1)
        for row in range(rows):
            bottom_y = h - 1 - row * pitch
            top_y = bottom_y - cell + 1
            if top_y < 0:
                continue
            if dots:
                box = [cx - cell / 2, bottom_y - cell + 1, cx + cell / 2 - 1, bottom_y]
                md.ellipse(box, fill=255)
                dd.ellipse(box, fill=dim_color)
            else:
                box = [x0, top_y, x1, bottom_y]
                radius = min(2, max(1, cell // 3))
                md.rounded_rectangle(box, radius=radius, fill=255)
                dd.rounded_rectangle(box, radius=radius, fill=dim_color)
    base_gradient = gradient((w, h), static_c1, static_c2, "horizontal")
    return all_mask, dim, base_gradient, bw, cell, pitch, rows


def _music_matrix_large(w, h, bars, gap, mirror, bands, peaks, c1, c2, show_peaks, dots, static_c1, static_c2):
    """Fast large LED/dot equalizer: cached dim grid, one lit mask and coloured top cells."""
    all_mask, dim, base_gradient, bw, cell, pitch, rows = _music_matrix_assets(
        w, h, bars, gap, dots, static_c1, static_c2)
    count = bars // 2 if mirror else bars
    levels, peak_values = _music_sample_pairs(bands, peaks, count, mirror)
    lit_mask = Image.new("L", (w, h), 0)
    ld = ImageDraw.Draw(lit_mask)
    active = []
    for k in range(count):
        level, peak = levels[k], peak_values[k]
        lit = max(1, min(rows, int(round(level * (rows - 1))) + 1))
        peak_row = max(0, min(rows - 1, int(round(peak * (rows - 1)))))
        positions = (bars // 2 - 1 - k, bars // 2 + k) if mirror else (k,)
        for pos in positions:
            if pos < 0 or pos >= bars:
                continue
            x0 = int(round(pos * (bw + gap)))
            x1 = max(x0, int(round(pos * (bw + gap) + bw)) - 1)
            top_y = h - 1 - (lit - 1) * pitch - cell + 1
            if top_y > h - 1:
                continue
            ld.rectangle([x0, max(0, top_y), x1, h - 1], fill=255)
            active.append((pos, x0, x1, lit, peak_row, peak))
    lit_cells = ImageChops.multiply(all_mask, lit_mask)
    art = dim.copy()
    art.paste(base_gradient, (0, 0), lit_cells)
    accent_dynamic = c1 != static_c1 or c2 != static_c2
    if accent_dynamic or show_peaks:
        ad = ImageDraw.Draw(art)
    for pos, x0, x1, lit, peak_row, peak in active:
        color_t = pos / max(1, bars - 1)
        accent = _music_mix(c1, c2, color_t)
        cx = pos * (bw + gap) + bw / 2
        if accent_dynamic:
            bottom_y = h - 1 - (lit - 1) * pitch
            top_y = bottom_y - cell + 1
            if top_y >= 0:
                if dots:
                    ad.ellipse([cx - cell / 2, bottom_y - cell + 1, cx + cell / 2 - 1, bottom_y], fill=accent)
                else:
                    ad.rounded_rectangle([x0, top_y, x1, bottom_y], radius=min(2, max(1, cell // 3)), fill=accent)
        if show_peaks and peak > 0.035:
            bottom_y = h - 1 - peak_row * pitch
            top_y = bottom_y - cell + 1
            if top_y < 0:
                continue
            cap = _music_lighten(accent, 0.58)
            if dots:
                ad.ellipse([cx - cell / 2, bottom_y - cell + 1, cx + cell / 2 - 1, bottom_y], fill=cap)
            else:
                ad.rounded_rectangle([x0, top_y, x1, bottom_y], radius=min(2, max(1, cell // 3)), fill=cap)
    return art


def _music_wave(w, h, bars, mirror, bands, peaks, c1, c2, show_peaks, fill_c1=None, fill_c2=None, ultra=False):
    """上下对称、流光描边的连续平滑波形。"""
    fill_c1, fill_c2 = fill_c1 or c1, fill_c2 or c2
    raw_values, raw_peaks = _music_wave_pairs(bands, peaks, bars, mirror)
    values = _music_smooth(raw_values)
    peak_values = _music_smooth(raw_peaks)
    if not values:
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cy = (h - 1) / 2
    amp = max(1.0, h / 2 - 3)
    n = len(values)
    if ultra:
        core = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        cd = ImageDraw.Draw(core)
        top = [(i * (w - 1) / max(1, n - 1), cy - amp * v) for i, v in enumerate(values)]
        bottom = [(px, 2 * cy - py) for px, py in top]
        line_w = 1 if w * h >= 320000 else 2
        for i in range(n - 1):
            t = i / max(1, n - 1)
            bright = _music_lighten(_music_mix(c1, c2, t), 0.20)
            cd.line([top[i], top[i + 1]], fill=bright, width=line_w, joint="curve")
            cd.line([bottom[i], bottom[i + 1]], fill=bright, width=line_w, joint="curve")
        if show_peaks:
            r = max(1.0, min(2.0, h / 120))
            for i in range(0, n, 8):
                p = peak_values[i]
                if p > 0.035:
                    px = i * (w - 1) / max(1, n - 1)
                    t = i / max(1, n - 1)
                    cap = _music_lighten(_music_mix(c1, c2, t), 0.68, 235)
                    for dy in (-amp * p, amp * p):
                        cd.ellipse([px - r, cy + dy - r, px + r, cy + dy + r], fill=cap)
        return core
    art = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ad = ImageDraw.Draw(art)

    def at(seq, px):
        return seq[min(n - 1, int(round(px * (n - 1) / max(1, w - 1))))]

    for px in range(w):
        v = at(values, px)
        half = amp * v
        t = px / max(1, w - 1)
        # 透明度保持固定：曲线起伏时只有边界移动，内部静止像素无需重复传输到副屏。
        ad.line([(px, cy - half), (px, cy + half)], fill=_music_mix(fill_c1, fill_c2, t, 52))
    ad.line([(0, cy), (w - 1, cy)], fill=_music_mix(c1, c2, 0.5, 34), width=1)
    top = [(i * (w - 1) / max(1, n - 1), cy - amp * v) for i, v in enumerate(values)]
    bottom = [(px, 2 * cy - py) for px, py in top]
    line_w = max(1, min(3, 1 + int(h / 34)))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    core = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(core)
    for i in range(n - 1):
        t = i / max(1, n - 1)
        gd.line([top[i], top[i + 1]], fill=_music_mix(c1, c2, t, 64), width=line_w + 4, joint="curve")
        gd.line([bottom[i], bottom[i + 1]], fill=_music_mix(c1, c2, t, 64), width=line_w + 4, joint="curve")
        bright = _music_lighten(_music_mix(c1, c2, t), 0.14)
        cd.line([top[i], top[i + 1]], fill=bright, width=line_w, joint="curve")
        cd.line([bottom[i], bottom[i + 1]], fill=bright, width=line_w, joint="curve")
    if show_peaks:
        r = max(1.0, min(2.0, h / 50))
        for i in range(0, n, 4):
            p = peak_values[i]
            if p > 0.035:
                px = i * (w - 1) / max(1, n - 1)
                t = i / max(1, n - 1)
                cap = _music_lighten(_music_mix(c1, c2, t), 0.62, 225)
                for dy in (-amp * p, amp * p):
                    ad.ellipse([px - r, cy + dy - r, px + r, cy + dy + r], fill=cap)
    art = Image.alpha_composite(art, glow)
    return Image.alpha_composite(art, core)


def _music_area(w, h, bars, mirror, bands, peaks, c1, c2, show_peaks, fill_c1=None, fill_c2=None, fast_fill=False, ultra=False):
    """从底部升起的渐变极光山峦，顶部用发光曲线勾边。"""
    fill_c1, fill_c2 = fill_c1 or c1, fill_c2 or c2
    raw_values, raw_peaks = _music_wave_pairs(bands, peaks, bars, mirror)
    values = _music_smooth(raw_values)
    peak_values = _music_smooth(raw_peaks)
    if not values:
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))
    n = len(values)
    min_h = max(2, int(h * 0.07))
    span = max(1, h - min_h - 1)

    if ultra:
        core = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        cd = ImageDraw.Draw(core)
        crest = [(i * (w - 1) / max(1, n - 1), h - 1 - (min_h + span * v)) for i, v in enumerate(values)]
        line_w = 1 if w * h >= 320000 else 2
        for i in range(n - 1):
            t = i / max(1, n - 1)
            bright = _music_lighten(_music_mix(c1, c2, t), 0.24)
            cd.line([crest[i], crest[i + 1]], fill=bright, width=line_w, joint="curve")
        if show_peaks:
            r = max(1.0, min(2.0, h / 120))
            for i in range(0, n, 8):
                p = peak_values[i]
                if p > 0.035:
                    px = i * (w - 1) / max(1, n - 1)
                    py = h - 1 - (min_h + span * p)
                    t = i / max(1, n - 1)
                    cd.ellipse([px - r, py - r, px + r, py + r], fill=_music_lighten(_music_mix(c1, c2, t), 0.68, 235))
        return core

    def at(seq, px):
        return seq[min(n - 1, int(round(px * (n - 1) / max(1, w - 1))))]

    art = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ad = ImageDraw.Draw(art)
    crest = []
    for px in range(w):
        v = at(values, px)
        top = h - 1 - (min_h + span * v)
        t = px / max(1, w - 1)
        if fast_fill:
            # 大面积动画使用固定半透明帘幕，避免整片填充每帧都发生颜色/透明度变化。
            ad.line([(px, top), (px, h - 1)], fill=_music_mix(fill_c1, fill_c2, t, 70))
        else:
            # 下部半透明、靠近波峰更明亮，形成极光帘幕般的层次。
            ad.line([(px, top), (px, h - 1)], fill=_music_mix(fill_c1, fill_c2, t, 58))
            ad.line([(px, top), (px, top + (h - top) * 0.62)], fill=_music_mix(fill_c1, fill_c2, t, 92))
            ad.line([(px, top), (px, top + (h - top) * 0.30)], fill=_music_mix(fill_c1, fill_c2, t, 142))
        crest.append((px, top))
    line_w = max(1, min(3, 1 + int(h / 34)))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    core = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(core)
    for i in range(w - 1):
        t = i / max(1, w - 2)
        gd.line([crest[i], crest[i + 1]], fill=_music_mix(c1, c2, t, 78), width=line_w + 4, joint="curve")
        bright = _music_lighten(_music_mix(c1, c2, t), 0.20)
        cd.line([crest[i], crest[i + 1]], fill=bright, width=line_w, joint="curve")
    if show_peaks:
        r = max(1.0, min(2.2, h / 46))
        for i in range(0, n, 4):
            p = peak_values[i]
            if p > 0.035:
                px = i * (w - 1) / max(1, n - 1)
                py = h - 1 - (min_h + span * p)
                t = i / max(1, n - 1)
                ad.ellipse([px - r, py - r, px + r, py + r], fill=_music_lighten(_music_mix(c1, c2, t), 0.66, 230))
    art = Image.alpha_composite(art, glow)
    out = Image.alpha_composite(art, core)
    if not mirror and w >= 120 and h >= 80:
        # 作为歌词背景的单幅极光山峦：左右与底部柔和收边，避免出现矩形色块边界。
        fx, fy = max(24.0, min(64.0, w * .14)), max(24.0, min(64.0, h * .20))
        xx = np.arange(w, dtype=np.float32)
        yy = np.arange(h, dtype=np.float32)
        edge_x = np.clip(np.minimum(xx / fx, (w - 1 - xx) / fx), 0.0, 1.0)
        edge_y = np.clip((h - 1 - yy) / fy, 0.0, 1.0)
        feather = (edge_y[:, None] * edge_x[None, :] * 255.0).astype(np.uint8)
        out.putalpha(ImageChops.multiply(out.getchannel("A"), Image.fromarray(feather, "L")))
    return out


def w_music(layer, d, wd, box, ctx):
    """随系统声音起伏的音乐律动，可选 5 种不同风格的频谱。"""
    x, y, w, h = box
    style = str(wd.get("style") or "bars").strip().lower()
    if style not in MUSIC_STYLES:
        style = "bars"
    bars = max(4, min(160 if style == "area" else 64, int(wd.get("bars", 32))))
    mirror = bool(wd.get("mirror", True))
    if mirror and bars % 2:
        bars = min(64, bars + 1)
    gap = max(0, min(12, int(wd.get("gap", 2))))
    bg = color(wd.get("bg"), ctx.skin, "#00000000")
    if bg[3]:
        d.rounded_rectangle([x, y, x + w - 1, y + h - 1], radius=max(2, min(12, h // 5)), fill=bg)
    bands = ctx.values.get("music_bands") or ()
    peaks = ctx.values.get("music_peaks") or ()
    base_c1 = color(wd.get("color"), ctx.skin, "#00dcff")
    base_c2 = color(wd.get("color2"), ctx.skin, "#ff4fa0")
    reactive = bool(wd.get("color_react", True))
    if reactive:
        c1, c2 = _music_reactive_colors(ctx.values, base_c1, base_c2)
    else:
        c1, c2 = base_c1, base_c2
    show_peaks = bool(wd.get("peaks", True))
    if style == "bars":
        large = w * h >= MUSIC_LARGE_PIXELS
        if large and reactive:
            tip_h = max(3, min(4, int(round(h * 0.012))))
            _music_bars(d, box, bars, gap, mirror, bands, peaks, base_c1, base_c2, show_peaks,
                        tip_c1=c1, tip_c2=c2, tip_h=tip_h)
        else:
            _music_bars(d, box, bars, gap, mirror, bands, peaks, c1, c2, show_peaks)
        return
    if style in ("blocks", "dots"):
        large = w * h >= MUSIC_LARGE_PIXELS
        if large:
            art = _music_matrix_large(w, h, bars, gap, mirror, bands, peaks, c1, c2, show_peaks,
                                      style == "dots", base_c1, base_c2)
        else:
            art = _music_matrix(w, h, bars, gap, mirror, bands, peaks, c1, c2, show_peaks, dots=style == "dots")
    elif style == "wave":
        large = w * h >= MUSIC_LARGE_PIXELS
        ultra = w * h >= MUSIC_ULTRA_PIXELS
        fill_c1, fill_c2 = (base_c1, base_c2) if large and reactive else (c1, c2)
        art = _music_wave(w, h, bars, mirror, bands, peaks, c1, c2, show_peaks, fill_c1, fill_c2, ultra=ultra)
    elif style == "area":
        large = w * h >= MUSIC_LARGE_PIXELS
        ultra = w * h >= MUSIC_ULTRA_PIXELS
        fill_c1, fill_c2 = (base_c1, base_c2) if large and reactive else (c1, c2)
        art = _music_area(w, h, bars, mirror, bands, peaks, c1, c2, show_peaks, fill_c1, fill_c2,
                          fast_fill=large, ultra=ultra)
    else:
        art = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    layer.alpha_composite(art, (x, y))


WIDGETS = {"text": w_text, "lyric": w_lyric, "album": w_album, "panel": w_panel, "bar": w_bar, "gauge": w_gauge, "graph": w_graph, "vector": w_vector,
           "media": w_media, "weather_icon": w_weather_icon, "forecast": w_forecast,
           "deco": w_deco, "brand": w_brand, "drives": w_drives, "music": w_music}


FONT_DEFAULTS = {"font_title": "msyhbd.ttc", "font_num": "msyhbd.ttc", "font": "msyh.ttc"}

# 所有主题共用的数据含义词典。走势图头部、进度控件和编辑器提示使用同一套名称，
# 保证曲线改为温度趋势后不会再沿用“占用率”等过时说明。
VALUE_CAPTIONS = {
    "cpu_percent": "CPU 占用", "gpu_percent": "GPU 占用", "ram_percent": "内存占用",
    "cpu_temp": "CPU 温度", "gpu_temp": "GPU 温度", "net_down": "下载速度", "net_up": "上传速度",
    "ping_ms": "网络延迟", "disk_read_kbps": "磁盘读取", "disk_write_kbps": "磁盘写入",
    "media_progress": "播放进度",
}


def _automatic_caption(widget):
    setting = widget.get("label", True)
    if setting is False or (isinstance(setting, str) and setting):
        return ""
    return VALUE_CAPTIONS.get(widget.get("value"), "")


def _has_value_readout_near(graph, widgets, values):
    """上方或紧邻位置已经显示同一变量的实时数值时，自动标题不再重复。"""
    value = str(graph.get("value") or "")
    if not value:
        return False
    token = re.compile(r"\{\s*" + re.escape(value) + r"(?:\s*[:!][^{}]*)?\s*\}")
    gx, gy, gw, gh = (float(graph.get(k, 0)) for k in ("x", "y", "w", "h"))
    for other in widgets:
        if not isinstance(other, dict) or other is graph or other.get("type") != "text" or other.get("hidden"):
            continue
        raw = str(other.get("text", ""))
        if not token.search(raw):
            continue
        ox, oy, ow, oh = (float(other.get(k, 0)) for k in ("x", "y", "w", "h"))
        above = (oy < gy and gy - 130 <= oy + oh <= gy + 8
                 and ox + ow >= gx - 24 and ox <= gx + gw + 24)
        vertical_overlap = min(oy + oh, gy + gh) - max(oy, gy) >= -8
        left_value = ox + ow <= gx + 12 and gx - (ox + ow) <= 180 and vertical_overlap
        right_value = ox >= gx + gw - 12 and ox - (gx + gw) <= 180 and vertical_overlap
        if not (above or left_value or right_value):
            continue
        rendered = fill_template(raw, values)
        if any(ch.isdigit() for ch in rendered):
            return True
    return False


def prepare_graph_captions(widgets, values):
    """为每帧生成轻量显示策略；上方已有同变量读数的图表不再叠加同义标题。"""
    out = []
    for widget in widgets:
        if (isinstance(widget, dict) and widget.get("type") == "graph" and _automatic_caption(widget)
                and _has_value_readout_near(widget, widgets, values)):
            widget = dict(widget, _hide_auto_caption=True)
        out.append(widget)
    return out


class Context:
    def __init__(self, values, history, forecast, skin, media, drives=(), preview=False):
        self.values, self.history, self.forecast, self.skin, self.media = values, history, forecast, skin, media
        self.drives, self.preview = list(drives), preview


_STATIC_SCENES = OrderedDict()
_STATIC_SCENES_LOCK = threading.Lock()


def _static_scene(skin, size, kind, c1, c2, direction, use_decor, ctx, decor_source=None):
    """缓存渐变/纯色背景和静态皮肤装饰，每帧只复制一张合成好的底图。"""
    decor_source = decor_source if decor_source is not None else skin.get("decor", ())
    key = (tuple(size), kind, c1, c2, direction, id(skin), id(decor_source), use_decor)
    with _STATIC_SCENES_LOCK:
        entry = _STATIC_SCENES.get(key)
        if entry is not None and entry[0] is skin and entry[1] is decor_source:
            _STATIC_SCENES.move_to_end(key)
            return entry[2].copy()
    canvas = Image.new("RGBA", size, c1) if kind == "color" else gradient(size, c1, c2, direction)
    if use_decor:
        sx, sy = size[0] / 800, size[1] / 480
        for deco in decor_source:
            if deco.get("animated"):  # 动态装饰由 render() 每帧叠加，静态底图仍然只缓存一次
                continue
            wd = dict(deco, x=deco.get("x", 0) * sx, y=deco.get("y", 0) * sy,
                      w=deco.get("w", 100) * sx, h=deco.get("h", 40) * sy)
            fn = WIDGETS.get(wd.get("type"))
            if not fn:
                continue
            box = (int(wd.get("x", 0)), int(wd.get("y", 0)), max(1, int(wd.get("w", 100))), max(1, int(wd.get("h", 40))))
            layer = Image.new("RGBA", size, (0, 0, 0, 0))
            try:
                fn(layer, ImageDraw.Draw(layer), wd, box, ctx)
            except Exception as e:
                print("decor", wd.get("type"), e)
            canvas.alpha_composite(layer)
    with _STATIC_SCENES_LOCK:
        _STATIC_SCENES[key] = (skin, decor_source, canvas)
        _STATIC_SCENES.move_to_end(key)
        while len(_STATIC_SCENES) > 8:
            _STATIC_SCENES.popitem(last=False)
    return canvas.copy()


def _draw_dynamic_decors(canvas, skin, size, ctx, overlay, decor_source=None):
    """在缓存底图或控件之上叠加同一帧的动态装饰；overlay 决定层级。"""
    source = decor_source if decor_source is not None else skin.get("decor", ())
    decors = [d for d in source if d.get("animated") and bool(d.get("overlay")) == overlay]
    if not decors:
        return
    sx, sy = size[0] / 800, size[1] / 480
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    for deco in decors:
        wd = dict(deco, x=deco.get("x", 0) * sx, y=deco.get("y", 0) * sy,
                  w=deco.get("w", 100) * sx, h=deco.get("h", 40) * sy)
        fn = WIDGETS.get(wd.get("type"))
        if not fn:
            continue
        box = (int(wd.get("x", 0)), int(wd.get("y", 0)), max(1, int(wd.get("w", 100))), max(1, int(wd.get("h", 40))))
        try:
            fn(layer, draw, wd, box, ctx)
        except Exception as e:
            print("decor", wd.get("type"), e)
    canvas.alpha_composite(layer)


def render(screen, size, ctx):
    bg = screen.get("background", {})
    kind = bg.get("type", "gradient")
    c1 = color(bg.get("color1"), ctx.skin, "#101830")
    use_decor = bool(screen.get("skin_decor", True) and not ctx.skin.get("decor_off"))
    widgets = list(screen.get("widgets", []))
    # 歌词始终压在其他控件之上，像 Apple Music 进入歌词页后统一切换全屏层次。
    widgets = [w for w in widgets if w.get("type") != "lyric"] + [w for w in widgets if w.get("type") == "lyric"]
    widgets = prepare_graph_captions(widgets, ctx.values)
    decor_source = screen.get("bg_decor") if isinstance(screen.get("bg_decor"), list) else ctx.skin.get("decor", ())
    is_media_bg = kind == "media" and bool(bg.get("file"))
    if is_media_bg:
        canvas = Image.new("RGBA", size, c1)
        frame = ctx.media.get(bg["file"], size, bg.get("fit", "cover"), int(bg.get("fps", 5)))
        if frame is not None:
            canvas.alpha_composite(frame)
    else:
        canvas = _static_scene(ctx.skin, size, kind, c1, color(bg.get("color2"), ctx.skin, "#3c1450"),
                               bg.get("direction", "vertical"), use_decor, ctx, decor_source)
        if use_decor:
            _draw_dynamic_decors(canvas, ctx.skin, size, ctx, overlay=False, decor_source=decor_source)
    if use_decor and is_media_bg:  # 媒体背景每帧变化，静态与背景层动态装饰都在控件下方逐帧合成
        sx, sy = size[0] / 800, size[1] / 480
        widgets = [dict(d, x=d.get("x", 0) * sx, y=d.get("y", 0) * sy, w=d.get("w", 100) * sx, h=d.get("h", 40) * sy)
                   for d in decor_source if not (d.get("animated") and d.get("overlay"))] + widgets
    # 所有控件共用一张透明暂存层，只合成并清理控件实际占用的矩形。
    # 旧实现每个文字/面板都新建并整屏合成 800×480 RGBA，静态底图虽已缓存，
    # 但几十个全屏 alpha_composite 仍会吞掉三分之一帧预算。
    scratch = Image.new("RGBA", size, (0, 0, 0, 0))
    draw_scratch = ImageDraw.Draw(scratch)
    for wd in widgets:
        if wd.get("hidden") and wd.get("type") != "lyric":
            continue
        if wd.get("show_if") and not template_available(wd["show_if"], ctx.values):
            continue
        f = wd.get("font")
        if isinstance(f, str) and f.startswith("$"):  # fonte da skin: $font_title, $font_num, $font
            wd = dict(wd, font=ctx.skin.get(f[1:]) or FONT_DEFAULTS.get(f[1:], "msyh.ttc"))
        fn = WIDGETS.get(wd.get("type"))
        if not fn:
            continue
        box = (int(wd.get("x", 0)), int(wd.get("y", 0)), max(1, int(wd.get("w", 100))), max(1, int(wd.get("h", 40))))
        bx, by, bw, bh = box
        pad = 12
        left, top = max(0, bx - pad), max(0, by - pad)
        right, bottom = min(size[0], bx + bw + pad), min(size[1], by + bh + pad)
        region = (left, top, right, bottom)
        try:
            fn(scratch, draw_scratch, wd, box, ctx)
        except Exception as e:
            print("widget", wd.get("type"), e)
        if right > left and bottom > top:
            canvas.alpha_composite(scratch, dest=(left, top), source=region)
            scratch.paste((0, 0, 0, 0), region)
    if use_decor:  # 光尘、萤火、霓虹追光等前景动态元素位于内容上方
        _draw_dynamic_decors(canvas, ctx.skin, size, ctx, overlay=True, decor_source=decor_source)
    return canvas.convert("RGB")
