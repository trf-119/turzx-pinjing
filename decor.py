"""Desenhos procedurais usados pelos temas (raios, esferas, grades, horizontes…), o selo
de fabricante de CPU/GPU e a lista de unidades de disco.

Tudo é desenhado em código: nenhum logo ou arte de terceiros é incluído no programa.
"""
import math
import os
import random
import time
from functools import lru_cache

from paths import ASSETS_DIR
from PIL import Image, ImageDraw, ImageFilter

# ---------------------------------------------------------------- formas básicas

def star_points(cx, cy, r_out, r_in, n=5, rot=-90):
    pts = []
    for i in range(n * 2):
        r = r_out if i % 2 == 0 else r_in
        a = math.radians(rot + i * 180 / n)
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _with_alpha(c, a):
    return c[:3] + (int(c[3] * a),)


# ---------------------------------------------------------------- estilos decorativos
# Cada função recebe (layer RGBA, draw, caixa, c1, c2, wd) e desenha dentro da caixa.

def deco_rays(layer, d, box, c1, c2, wd):
    """Explosão de energia: raios alternados a partir do centro."""
    x, y, w, h = box
    cx, cy = x + w * float(wd.get("cx", 0.5)), y + h * float(wd.get("cy", 0.5))
    n = int(wd.get("count", 24))
    r = math.hypot(w, h)
    for i in range(n):
        a0, a1 = 2 * math.pi * i / n, 2 * math.pi * (i + 0.5) / n
        d.polygon([(cx, cy), (cx + r * math.cos(a0), cy + r * math.sin(a0)),
                   (cx + r * math.cos(a1), cy + r * math.sin(a1))], fill=c1 if i % 2 == 0 else c2)


def deco_glow(layer, d, box, c1, c2, wd):
    """Brilho radial suave (aura)."""
    x, y, w, h = box
    g = Image.radial_gradient("L").resize((w, h))
    g = g.point(lambda v: 255 - v)
    glow = Image.new("RGBA", (w, h), c1)
    glow.putalpha(g.point(lambda v: int(v * c1[3] / 255)))
    layer.alpha_composite(glow, (x, y))


def deco_aurora(layer, d, box, c1, c2, wd):
    """苹果风深色壁纸：覆盖整屏、边缘自然衰减的蓝青紫粉极光雾。"""
    x, y, w, h = box
    import numpy as np
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    def light(cx, cy, rx, ry, color, strength):
        dx = (xx / max(1, w - 1) - cx) / rx
        dy = (yy / max(1, h - 1) - cy) / ry
        fall = np.clip(1.0 - dx * dx - dy * dy, 0.0, 1.0)
        fall = fall * fall * (3.0 - 2.0 * fall)
        rgba = np.empty((h, w, 4), dtype=np.uint8)
        rgba[..., 0], rgba[..., 1], rgba[..., 2] = color[:3]
        rgba[..., 3] = np.clip(fall * strength * 255.0, 0, 255).astype(np.uint8)
        layer.alpha_composite(Image.fromarray(rgba, "RGBA"), (x, y))

    r1, g1, b1 = c1[:3]
    r2, g2, b2 = c2[:3]
    # 四团颜色相互重叠但都完整衰减至透明，不在屏幕内部留下矩形边界。
    light(0.04, 0.92, 0.72, 0.76, (r1, g1, b1), min(0.46, c1[3] / 255.0))
    light(0.96, 0.08, 0.72, 0.78, (r2, g2, b2), min(0.42, c2[3] / 255.0))
    light(0.88, 0.78, 0.48, 0.58, (int(r2 * .62 + g1 * .38), int(g2 * .45 + g1 * .55), int(b2 * .78 + b1 * .22)), 0.24)
    light(0.10, 0.18, 0.50, 0.54, (int(r1 * .72 + g1 * .28), int(g1 * .88 + b1 * .12), int(b1 * .92 + r1 * .08)), 0.20)


def deco_orb(layer, d, box, c1, c2, wd):
    """Esfera de cristal com estrelas (o número vem de 'count')."""
    x, y, w, h = box
    s = min(w, h)
    ox, oy = x + (w - s) // 2, y + (h - s) // 2
    orb = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    grad = Image.radial_gradient("L").resize((s, s))
    base = Image.new("RGBA", (s, s), c1)
    dark = Image.new("RGBA", (s, s), tuple(int(v * 0.55) for v in c1[:3]) + (255,))
    body = Image.composite(dark, base, grad)
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, s - 1, s - 1], fill=255)
    orb.paste(body, (0, 0), mask)
    od = ImageDraw.Draw(orb)
    n = max(1, min(7, int(wd.get("count", 4))))
    pos = [(0.5, 0.5)] if n == 1 else [(0.5 + 0.2 * math.cos(2 * math.pi * k / n - 1.2),
                                         0.52 + 0.2 * math.sin(2 * math.pi * k / n - 1.2)) for k in range(n)]
    for px, py in pos:
        od.polygon(star_points(px * s, py * s, s * 0.11, s * 0.045), fill=c2)
    od.ellipse([s * 0.22, s * 0.14, s * 0.42, s * 0.30], fill=(255, 255, 255, 140))  # reflexo
    layer.alpha_composite(orb, (ox, oy))


def deco_stars(layer, d, box, c1, c2, wd):
    x, y, w, h = box
    rnd = random.Random(int(wd.get("seed", 7)))
    for _ in range(int(wd.get("count", 40))):
        px, py, r = x + rnd.random() * w, y + rnd.random() * h, rnd.uniform(1, 3.5)
        d.polygon(star_points(px, py, r * 2, r * 0.8, 4), fill=c1 if rnd.random() > 0.3 else c2)


def deco_spiral(layer, d, box, c1, c2, wd):
    """Espiral (redemoinho) a partir do centro."""
    x, y, w, h = box
    cx, cy, s = x + w / 2, y + h / 2, min(w, h) / 2
    turns = float(wd.get("count", 3))
    pts = [(cx + s * t / (turns * 2 * math.pi) * math.cos(t), cy + s * t / (turns * 2 * math.pi) * math.sin(t))
           for t in [i * 0.05 for i in range(int(turns * 2 * math.pi / 0.05))]]
    d.line(pts, fill=c1, width=int(wd.get("thickness", 6)), joint="curve")
    d.ellipse([cx - s * 0.08, cy - s * 0.08, cx + s * 0.08, cy + s * 0.08], fill=c2)


def deco_grid(layer, d, box, c1, c2, wd):
    """Grade de HUD; a cada 'count' linhas, uma mais forte."""
    x, y, w, h = box
    step = int(wd.get("step", 24))
    major = int(wd.get("count", 4))
    for i, gx in enumerate(range(x, x + w, step)):
        d.line([(gx, y), (gx, y + h)], fill=c2 if i % major == 0 else c1, width=1)
    for i, gy in enumerate(range(y, y + h, step)):
        d.line([(x, gy), (x + w, gy)], fill=c2 if i % major == 0 else c1, width=1)


def deco_dot_matrix(layer, d, box, c1, c2, wd):
    """Nothing OS 风格点阵：均匀小圆点，每隔 count 列/行出现一个强调点。"""
    x, y, w, h = box
    step, major = max(6, int(wd.get("step", 16))), max(2, int(wd.get("count", 5)))
    r = 1 if step < 12 else 2
    for j, gy in enumerate(range(y + step // 2, y + h, step)):
        for i, gx in enumerate(range(x + step // 2, x + w, step)):
            color = c2 if i % major == 0 and j % major == 0 else c1
            d.ellipse([gx - r, gy - r, gx + r, gy + r], fill=color)


def deco_scanlines(layer, d, box, c1, c2, wd):
    x, y, w, h = box
    for gy in range(y, y + h, int(wd.get("step", 4))):
        d.line([(x, gy), (x + w, gy)], fill=c1)


def deco_hex(layer, d, box, c1, c2, wd):
    """Colmeia de hexágonos."""
    x, y, w, h = box
    r = int(wd.get("step", 22))
    hw, hh = r * math.sqrt(3), r * 1.5
    rnd = random.Random(int(wd.get("seed", 3)))
    row = 0
    yy = y - r
    while yy < y + h + r:
        xx = x - hw + (hw / 2 if row % 2 else 0)
        while xx < x + w + hw:
            pts = [(xx + r * math.cos(math.radians(60 * k - 30)), yy + r * math.sin(math.radians(60 * k - 30)))
                   for k in range(6)]
            d.polygon(pts, outline=c1, fill=c2 if rnd.random() < 0.08 else None)
            xx += hw
        yy += hh
        row += 1


def deco_crosshair(layer, d, box, c1, c2, wd):
    """Mira: círculos e marcas."""
    x, y, w, h = box
    cx, cy, s = x + w / 2, y + h / 2, min(w, h) / 2
    t = int(wd.get("thickness", 3))
    d.ellipse([cx - s + t, cy - s + t, cx + s - t, cy + s - t], outline=c1, width=t)
    d.ellipse([cx - s * 0.55, cy - s * 0.55, cx + s * 0.55, cy + s * 0.55], outline=c1, width=max(1, t - 1))
    for a in (0, 90, 180, 270):
        dx, dy = math.cos(math.radians(a)), math.sin(math.radians(a))
        d.line([(cx + dx * s * 0.25, cy + dy * s * 0.25), (cx + dx * s * 1.0, cy + dy * s * 1.0)], fill=c1, width=t)
    d.ellipse([cx - t * 1.5, cy - t * 1.5, cx + t * 1.5, cy + t * 1.5], fill=c2)


def deco_stripes(layer, d, box, c1, c2, wd):
    """Faixas diagonais (estilo pintura de carro de corrida)."""
    x, y, w, h = box
    n = int(wd.get("count", 3))
    width = float(wd.get("thickness", 26))
    gap = width * 0.45
    slant = h * float(wd.get("slant", 0.6))
    start = x + w * float(wd.get("cx", 0.55))
    for i in range(n):
        x0 = start + i * (width + gap)
        d.polygon([(x0, y + h), (x0 + width, y + h), (x0 + width + slant, y), (x0 + slant, y)],
                  fill=c1 if i % 2 == 0 else c2)


def deco_speedlines(layer, d, box, c1, c2, wd):
    x, y, w, h = box
    rnd = random.Random(int(wd.get("seed", 11)))
    for _ in range(int(wd.get("count", 30))):
        ly = y + rnd.random() * h
        lx = x + rnd.random() * w * 0.8
        ln = rnd.uniform(0.1, 0.45) * w
        d.line([(lx, ly), (min(x + w, lx + ln), ly)], fill=c1 if rnd.random() > 0.25 else c2,
               width=rnd.choice((1, 1, 2, 3)))


def deco_skyline(layer, d, box, c1, c2, wd):
    """Silhueta de cidade com janelas acesas."""
    x, y, w, h = box
    rnd = random.Random(int(wd.get("seed", 5)))
    bx = x
    while bx < x + w:
        bw = rnd.randint(int(w * 0.04), int(w * 0.11))
        bh = rnd.randint(int(h * 0.25), h)
        top = y + h - bh
        d.rectangle([bx, top, bx + bw, y + h], fill=c1)
        if rnd.random() < 0.25:  # antena
            d.line([(bx + bw / 2, top), (bx + bw / 2, top - h * 0.08)], fill=c1, width=2)
        for wy in range(top + 6, y + h - 4, 9):
            for wx in range(bx + 4, bx + bw - 3, 7):
                if rnd.random() < 0.28:
                    d.rectangle([wx, wy, wx + 2, wy + 3], fill=c2)
        bx += bw + rnd.randint(0, 3)


def deco_checker(layer, d, box, c1, c2, wd):
    """Bandeira quadriculada."""
    x, y, w, h = box
    s = int(wd.get("step", 16))
    for j, gy in enumerate(range(y, y + h, s)):
        for i, gx in enumerate(range(x, x + w, s)):
            d.rectangle([gx, gy, min(gx + s, x + w) - 1, min(gy + s, y + h) - 1], fill=c1 if (i + j) % 2 else c2)


def deco_camo(layer, d, box, c1, c2, wd):
    """Camuflagem: manchas sobrepostas e desfocadas."""
    x, y, w, h = box
    rnd = random.Random(int(wd.get("seed", 9)))
    tmp = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    for _ in range(int(wd.get("count", 60))):
        cx, cy, r = rnd.random() * w, rnd.random() * h, rnd.uniform(0.03, 0.12) * max(w, h)
        td.ellipse([cx - r, cy - r * 0.6, cx + r, cy + r * 0.6], fill=c1 if rnd.random() > 0.5 else c2)
    layer.alpha_composite(tmp.filter(ImageFilter.GaussianBlur(2)), (x, y))


def deco_chevrons(layer, d, box, c1, c2, wd):
    """Divisas militares."""
    x, y, w, h = box
    n = int(wd.get("count", 3))
    t = h / (n * 2)
    for i in range(n):
        top = y + i * t * 1.6
        d.polygon([(x, top), (x + w / 2, top + t * 1.2), (x + w, top), (x + w, top + t),
                   (x + w / 2, top + t * 2.2), (x, top + t)], fill=c1 if i % 2 == 0 else c2)


def deco_leaf(layer, d, box, c1, c2, wd):
    """Folha estilizada com nervura em espiral (emblema de vila ninja genérico)."""
    x, y, w, h = box
    s = min(w, h)
    cx, cy = x + w / 2, y + h / 2
    d.polygon([(cx, cy - s * 0.48), (cx + s * 0.4, cy + s * 0.05), (cx, cy + s * 0.45), (cx - s * 0.4, cy + s * 0.05)],
              fill=c1)
    pts = [(cx + s * 0.25 * (t / 12) * math.cos(t), cy + s * 0.25 * (t / 12) * math.sin(t)) for t in
           [i * 0.1 for i in range(120)]]
    d.line(pts, fill=c2, width=max(2, int(s / 30)))


# ---------------------------------------------------------------- 动态氛围装饰
# 这些函数由 renderer 每帧调用。只绘制很小的光点、扫描线或描边流光，
# 背景和卡片仍来自缓存，因此不会为了动画每帧重画整张壁纸。

@lru_cache(maxsize=384)
def _glow_sprite(radius, rgb, peak, power):
    """柔和径向光点；按半径、颜色、亮度档位缓存，避免每帧做高斯模糊。"""
    radius = max(1, int(radius))
    size = radius * 2 + 1
    radial = Image.radial_gradient("L").resize((size, size)).point(lambda v: 255 - v)
    falloff = max(0.4, float(power))
    alpha = radial.point(lambda v: int(round(peak * (v / 255.0) ** falloff)))
    sprite = Image.new("RGBA", (size, size), rgb + (0,))
    sprite.putalpha(alpha)
    return sprite


def _blink_peak(color, factor, step=4):
    """把透明度量化到固定档位，让光点精灵可以稳定命中缓存。"""
    value = max(0.0, min(1.0, factor)) * color[3]
    return int(value // step) * step


def _anim_time(hz=15.0):
    """把氛围动画量化到固定帧率；显示循环仍跑 25–30 帧，只减少动画传输量。"""
    return math.floor(time.monotonic() * hz) / hz


def deco_motes(layer, d, box, c1, c2, wd):
    """缓慢上浮的微小光尘，像阳光或屏幕玻璃上的细微反光。"""
    x, y, w, h = box
    rnd = random.Random(int(wd.get("seed", 17)))
    now, speed = _anim_time(12), max(0.05, float(wd.get("speed", 1.0)))
    count, base_r = int(wd.get("count", 12)), max(1, int(wd.get("radius", 3)))
    for i in range(count):
        col = c1 if i % 2 == 0 else c2
        r = rnd.randint(max(2, base_r * 2 - 1), base_r * 2 + 2)
        bx, rise, phase = rnd.random(), rnd.uniform(5.0, 15.0) * speed, rnd.random()
        amp, sway, tw_speed, tw_phase = rnd.uniform(6, 26), rnd.uniform(.25, .75), rnd.uniform(1.1, 2.8), rnd.random()
        total = h + 2 * r + 8
        py_f = total - ((now * rise + phase * total) % total) - r
        px_f = bx * w + math.sin(now * sway + phase * 6.28) * amp
        if not (r <= py_f <= h - r):
            continue
        px = int(max(r, min(w - r - 1, round(px_f))))
        py = int(round(py_f))
        edge = max(0.0, min(1.0, py / 26.0, (h - py) / 26.0))
        twinkle = .38 + .62 * (.5 + .5 * math.sin(now * tw_speed + tw_phase * 6.28))
        peak = _blink_peak(col, edge * twinkle)
        if peak < 4:
            continue
        sprite = _glow_sprite(r, col[:3], peak, 2.1)
        layer.alpha_composite(sprite, (max(0, px - r), max(0, py - r)))


def deco_fireflies(layer, d, box, c1, c2, wd):
    """在卡片之上缓慢游走、明灭呼吸的萤火虫光点。"""
    x, y, w, h = box
    rnd = random.Random(int(wd.get("seed", 42)))
    now, speed = _anim_time(15), max(0.05, float(wd.get("speed", 1.0)))
    count, base_r = int(wd.get("count", 12)), max(1, int(wd.get("radius", 3)))
    canvas = ImageDraw.Draw(layer)
    for i in range(count):
        col = c1 if i % 2 == 0 else c2
        r = rnd.randint(max(2, base_r - 1), base_r + 1)
        bx, by = rnd.uniform(.08, .92), rnd.uniform(.10, .90)
        period, phase = rnd.uniform(6.5, 13.0) / speed, rnd.random() * 6.28
        ax, ay = rnd.uniform(.035, .105) * w, rnd.uniform(.04, .12) * h
        theta = now * 2 * math.pi / period + phase
        px_f = bx * w + math.sin(theta) * ax + math.sin(theta * 1.9 + phase) * ax * .22
        py_f = by * h + math.cos(theta * .83 + phase * .7) * ay + math.sin(theta * 2.2) * ay * .16
        px, py = int(round(px_f)), int(round(py_f))
        rr = r + 1
        if not (rr <= px <= w - rr - 1 and rr <= py <= h - rr - 1):
            continue
        twinkle = .14 + .86 * (.5 + .5 * math.sin(now * rnd.uniform(1.6, 3.2) * speed + phase * 3.1))
        peak = _blink_peak(col, twinkle)
        if peak < 4:
            continue
        layer.alpha_composite(_glow_sprite(rr, col[:3], peak, 2.65), (px - rr, py - rr))
        core = max(1, int(round(r * .34)))
        canvas.ellipse([px - core, py - core, px + core, py + core], fill=col[:3] + (min(255, peak + 52),))


def deco_embers(layer, d, box, c1, c2, wd):
    """从底部缓缓升起、带一小段尾迹的暖色余烬。"""
    x, y, w, h = box
    rnd = random.Random(int(wd.get("seed", 88)))
    now, speed = _anim_time(15), max(0.05, float(wd.get("speed", 1.0)))
    count, base_r = int(wd.get("count", 14)), max(1, int(wd.get("radius", 2)))
    canvas = ImageDraw.Draw(layer)
    for i in range(count):
        col = c1 if i % 2 == 0 else c2
        r = rnd.randint(base_r, base_r + 2)
        bx, phase = rnd.uniform(.04, .96), rnd.random()
        rise, total = rnd.uniform(16, 36) * speed, h + 38
        py_f = h + 10 - ((now * rise + phase * total) % total)
        drift = rnd.uniform(.03, .09) * w * (1 if rnd.random() > .5 else -1)
        px_f = bx * w + math.sin(now * rnd.uniform(.45, 1.05) * speed + phase * 6.28) * rnd.uniform(5, 17) + drift * (1 - py_f / h)
        px, py = int(round(px_f)), int(round(py_f))
        glow_r = r * 2
        if not (glow_r <= px <= w - glow_r - 1 and glow_r <= py <= h - glow_r - 1):
            continue
        fade = max(0.0, min(1.0, (h - py) / 120.0, py / 18.0))
        twinkle = .48 + .52 * (.5 + .5 * math.sin(now * rnd.uniform(2.4, 5.2) * speed + phase * 6.28))
        peak = _blink_peak(col, fade * twinkle)
        if peak < 4:
            continue
        layer.alpha_composite(_glow_sprite(glow_r, col[:3], peak, 2.25), (px - glow_r, py - glow_r))
        tail = int(r * 1.5 * twinkle) + 1
        canvas.line([(px, py), (px + int(-drift * .003), py + tail)], fill=col[:3] + (int(peak * .72),), width=max(1, r - 1))
        canvas.ellipse([px - 1, py - 1, px + 1, py + 1], fill=col[:3] + (min(255, peak + 34),))


def deco_glint(layer, d, box, c1, c2, wd):
    """极细的留白基线上，一缕微光来回滑过；适合克制、安静的主题。"""
    x, y, w, h = box
    d.line([(0, h - 1), (w - 1, h - 1)], fill=_with_alpha(c1, .42), width=1)
    now, speed = _anim_time(15), max(.01, float(wd.get("speed", .14)))
    count, tail = max(1, int(wd.get("count", 2))), max(8, min(w, int(wd.get("tail", 110))))
    for k in range(count):
        forward = k % 2 == 0
        p = (now * speed + k / count) % 1.0
        travel = p * (w + tail)
        for j in range(0, tail, 2):
            if forward:
                start, end = travel - j - 2, travel - j
            else:
                start, end = w - (travel - j), w - (travel - j - 2)
            a, b = max(0.0, start), min(float(w), end)
            if b <= a:
                continue
            strength = (1.0 - j / tail) ** 1.75
            fill = c2[:3] + (int(c2[3] * strength),)
            d.line([(int(a), h - 2), (max(int(a), int(b) - 1), h - 2)], fill=fill, width=2)


def deco_neon_rails(layer, d, box, c1, c2, wd):
    """圆角霓虹外框，洋红与电光青光束沿四条边追逐流动。"""
    x, y, w, h = box
    now = _anim_time(15)
    radius = max(6, int(min(w, h) * .055))
    thick = max(1, int(wd.get("thickness", 3)))
    inset = max(2, thick // 2 + 1)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, outline=_with_alpha(c1, .21), width=2)
    rails = [((radius, inset), (w - radius - 1, inset), c1),
             ((w - inset - 1, radius), (w - inset - 1, h - radius - 1), c2),
             ((w - radius - 1, h - inset - 1), (radius, h - inset - 1), c1),
             ((inset, h - radius - 1), (inset, radius), c2)]
    laps, tail, count = float(wd.get("speed", .07)), max(16, int(wd.get("tail", 132))), max(1, int(wd.get("count", 2)))
    for idx, (a, b, col) in enumerate(rails):
        horizontal = abs(b[1] - a[1]) < abs(b[0] - a[0])
        length = abs(b[0] - a[0]) if horizontal else abs(b[1] - a[1])
        sign = 1 if ((b[0] > a[0]) if horizontal else (b[1] > a[1])) else -1
        for k in range(count):
            p = (now * laps + k / count + idx * .17) % 1.0
            head = -tail + p * (length + tail)
            for j in range(0, tail, 2):
                s0, s1 = head - j - 2, head - j
                if s1 < 0 or s0 > length:
                    continue
                u0, u1 = max(0.0, s0), min(float(length), s1)
                if u1 <= u0:
                    continue
                alpha = int(col[3] * (1.0 - j / tail) ** 1.65)
                if alpha < 2:
                    continue
                fill = col[:3] + (alpha,)
                p0, p1 = a[0] + sign * u0, a[0] + sign * u1
                if horizontal:
                    d.line([(min(p0, p1), a[1]), (max(p0, p1), a[1])], fill=fill, width=thick)
                else:
                    q0, q1 = a[1] + sign * u0, a[1] + sign * u1
                    d.line([(a[0], min(q0, q1)), (a[0], max(q0, q1))], fill=fill, width=thick)


def deco_scanbeam(layer, d, box, c1, c2, wd):
    """终端屏幕自上而下的细扫描光束，带一小段渐隐余辉。"""
    x, y, w, h = box
    now = _anim_time(15)
    period = max(.5, float(wd.get("period", 6.0)))
    phase = (now / period) % 1.0
    tail = max(1, int(wd.get("tail", 6)))
    thick = max(1, int(wd.get("thickness", 1)))
    core = int(-tail * thick + phase * (h + tail * thick * 2))
    for j in range(tail, -1, -1):
        yy = core - j * thick
        if yy < 0 or yy + thick > h:
            continue
        strength = (1.0 - j / (tail + 1.0)) ** 2.1
        fill = c1[:3] + (max(1, int(c1[3] * strength)),)
        d.rectangle([0, yy, w - 1, yy + thick - 1], fill=fill)


def deco_starfield(layer, d, box, c1, c2, wd):
    """深空星场：细小星点各自按不同频率呼吸闪烁，几乎不占传输带宽。"""
    x, y, w, h = box
    rnd, now = random.Random(int(wd.get("seed", 77))), _anim_time(12)
    speed = max(.05, float(wd.get("speed", 1.0)))
    for i in range(int(wd.get("count", 46))):
        col = c1 if i % 3 != 0 else c2
        px, py = rnd.random() * w, rnd.random() * h
        phase, freq, size = rnd.random() * 6.283, rnd.uniform(.45, 1.9) * speed, rnd.choice((1, 1, 1, 2))
        glow = (.5 + .5 * math.sin(now * freq + phase)) ** 2.2
        alpha = int(col[3] * (.10 + .90 * glow))
        if alpha < 3:
            continue
        px, py = int(px), int(py)
        d.ellipse([px, py, px + size, py + size], fill=col[:3] + (alpha,))
        if size == 2 and glow > .72 and wd.get("cross", True):
            a = int(alpha * .46)
            d.line([(px - 2, py + 1), (px + 4, py + 1)], fill=col[:3] + (a,), width=1)
            d.line([(px + 1, py - 2), (px + 1, py + 4)], fill=col[:3] + (a,), width=1)


@lru_cache(maxsize=6)
def _matrix_rain_sprite(w, h, pitch, row_h, trail, speed, seed, tick, c1, c2):
    """按 8 Hz 节拍缓存整幅代码雨；渲染循环仍以 25–30 fps 运行，但不再重复画字符路径。"""
    sprite = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(sprite)
    now = tick / 8.0
    cols = max(1, (w - 8) // pitch)
    span = h + trail * row_h + row_h
    glyph_tick = int(now * 2.4)
    for col in range(cols):
        phase = ((col * 97 + seed * 41) % 211) / 211.0
        col_speed = speed * (.72 + ((col * 37 + seed) % 13) / 21.0)
        head = ((now * col_speed + phase * span + seed * 11) % span) - trail * row_h
        cx = 7 + col * pitch + (pitch - 8) // 2
        for j in range(trail):
            py = int(head - j * row_h)
            if py < 1 or py + 10 >= h - 1:
                continue
            strength = (1.0 - j / float(trail)) ** 1.55
            base = c2 if j == 0 else c1
            alpha = int(base[3] * strength)
            if alpha < 3:
                continue
            fill = base[:3] + (min(255, alpha),)
            bit = ((col * 17 + (j + glyph_tick // 3) * 31 + seed + (int(now * 1.3) if j == 0 else 0)) % 7) < 4
            gx = cx
            if bit:  # 1
                d.line([(gx + 2, py), (gx + 2, py + 9)], fill=fill, width=2)
                d.line([(gx, py + 7), (gx + 2, py + 9), (gx + 4, py + 6)], fill=fill, width=1)
                d.line([(gx, py + 2), (gx + 2, py), (gx + 4, py + 2)], fill=fill, width=1)
            else:      # 0
                d.rounded_rectangle([gx, py + 1, gx + 4, py + 8], radius=1, outline=fill, width=1)
    # 偶尔在列间落下一点更亮的头部光晕。
    if cols:
        pulse = .5 + .5 * math.sin(now * 1.7)
        px = 7 + int((now * 11 + seed) % max(1, cols)) * pitch + 2
        py = int((now * 21 + seed * 17) % max(1, h - 14))
        alpha = int(c2[3] * (.20 + .24 * pulse))
        if alpha > 2:
            d.ellipse([px - 2, py - 2, px + 2, py + 2], fill=c2[:3] + (alpha,))
    return sprite


def deco_matrix_rain(layer, d, box, c1, c2, wd):
    """黑客主题的矩阵代码雨：每列以不同速度下落 0/1 位流，头部冰亮、尾部渐隐。"""
    x, y, w, h = box
    pitch, row_h = max(16, int(wd.get("pitch", 28))), max(12, int(wd.get("row_height", 16)))
    trail, speed, seed = max(3, int(wd.get("trail", 11))), float(wd.get("speed", 34)), int(wd.get("seed", 23))
    tick = math.floor(time.monotonic() * 8.0)
    sprite = _matrix_rain_sprite(w, h, pitch, row_h, trail, speed, seed, tick, tuple(c1), tuple(c2))
    px, py = int(round(x)), int(round(y))
    layer.alpha_composite(sprite, (max(0, px), max(0, py)), (max(0, -px), max(0, -py)))


def deco_ink_bamboo(layer, d, box, c1, c2, wd):
    """水墨主题：右侧几枝随风轻摆的矢量竹叶，竹节与叶片均为几何路径。"""
    x, y, w, h = box; now = _anim_time(15); sp = float(wd.get("speed", 1)); rnd = random.Random(int(wd.get("seed", 31)))
    for k, bx in enumerate((w * .82, w * .88, w * .94)):
        lean = math.sin(now * .75 * sp + k * 1.4) * .035; top = h * (.02 + k * .07); pts = []
        for j in range(13):
            t = j / 12.0; pts.append((bx + (w * .04 * t * t) + math.sin(t * 5 + k) * lean * w, h - (h - top) * t))
        d.line(pts, fill=_with_alpha(c1, .72), width=max(2, 6 - k))
        for j in range(2, 13, 2):
            px, py = pts[j]; d.line([(px - 5, py), (px + 5, py)], fill=_with_alpha(c1, .9), width=2)
            for side in (-1, 1):
                if rnd.random() < .72:
                    ang = .55 * side + math.sin(now * 1.15 * sp + j + k) * .10; ln = rnd.uniform(18, 34)
                    ex, ey = px + math.cos(ang) * ln * side, py - math.sin(abs(ang)) * ln * .55
                    d.polygon([(px, py), ((px + ex) / 2 + 3 * side, (py + ey) / 2 - 4), (ex, ey), ((px + ex) / 2 - 2, (py + ey) / 2 + 3)], fill=_with_alpha(c2 if (j + k) % 3 == 0 else c1, .52))


def deco_light_disc(layer, d, box, c1, c2, wd):
    """TRON：同心识别盘与不闭合旋转光环。"""
    x, y, w, h = box; now = _anim_time(15) * float(wd.get("speed", 1)); standalone = wd.get("_vector_widget"); cx, cy = (w * .5, h * .5) if standalone else (w * .89, h * .24); r = min(w, h) * (.36 if standalone else .19)
    for i, k in enumerate((1.0, .72, .45)):
        rr = r * k; start = now * (38 + i * 21) * (1 if i % 2 == 0 else -1); col = c1 if i != 1 else c2
        for a in range(0, 360, 72): d.arc([cx - rr, cy - rr, cx + rr, cy + rr], start + a, start + a + 52, fill=_with_alpha(col, .58), width=max(2, 5 - i))
    d.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], fill=_with_alpha(c2, .9)); d.line([(cx - r * 1.25, cy), (cx + r * 1.25, cy)], fill=_with_alpha(c1, .35), width=1); d.line([(cx, cy - r * 1.25), (cx, cy + r * 1.25)], fill=_with_alpha(c1, .35), width=1)


def deco_star_burst(layer, d, box, c1, c2, wd):
    """红黑漫画：沿边角弹出的矢量星爆与四角星。"""
    x, y, w, h = box; now = _anim_time(15) * float(wd.get("speed", 1)); rnd = random.Random(int(wd.get("seed", 18)))
    for i in range(int(wd.get("count", 7))):
        px, py = rnd.uniform(.05, .95) * w, rnd.uniform(.06, .94) * h; base = rnd.uniform(5, 12); beat = (.5 + .5 * math.sin(now * 2.3 + i * 1.7)) ** 2
        rr = base * (.6 + .55 * beat); col = c1 if i % 3 else c2
        d.polygon(star_points(px, py, rr, rr * .25, 4, rot=now * 12 + i * 17), fill=_with_alpha(col, .32 + .55 * beat))
        if i == 0: d.polygon(star_points(px, py, rr * .48, rr * .12, 4, rot=now * 12), fill=_with_alpha(c2, .75))


def deco_gears(layer, d, box, c1, c2, wd):
    """实验室：一对反向旋转的矢量齿轮，带轮齿、轴心与轮辐。"""
    x, y, w, h = box; now = _anim_time(15) * float(wd.get("speed", 1))
    def gear(cx, cy, r, teeth, angle, col):
        pts = []
        for i in range(teeth * 4):
            a = angle + i * 2 * math.pi / (teeth * 4); rr = r if i % 4 in (0, 1) else r * .78; pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        d.polygon(pts, outline=_with_alpha(col, .55), fill=_with_alpha(col, .10))
        for i in range(6):
            a = angle + i * math.pi / 3; d.line([(cx + r * .18 * math.cos(a), cy + r * .18 * math.sin(a)), (cx + r * .66 * math.cos(a), cy + r * .66 * math.sin(a))], fill=_with_alpha(col, .48), width=max(2, int(r * .07)))
        d.ellipse([cx - r * .19, cy - r * .19, cx + r * .19, cy + r * .19], outline=_with_alpha(col, .7), width=2)
    if wd.get("_vector_widget"):
        r1 = min(w, h) * .255; r2 = r1 * .69; gear(w * .39, h * .51, r1, 11, now * .42, c1); gear(w * .39 + (r1 + r2) * .86, h * .51 + (r1 + r2) * .24, r2, 9, -now * .61 + .15, c2)
    else:
        gear(w * .80, h * .24, 42, 11, now * .42, c1); gear(w * .91, h * .36, 29, 9, -now * .61 + .15, c2)


def deco_dot_glyph(layer, d, box, c1, c2, wd):
    """Nothing 点阵环：由小圆点组成的脉冲环，红色点波向外扩散。"""
    x, y, w, h = box; now = _anim_time(15) * float(wd.get("speed", 1)); standalone = wd.get("_vector_widget"); cx, cy = (w * .5, h * .5) if standalone else (w * .89, h * .23); base = min(w, h) * .065 if standalone else 16.0
    for ring, rr in enumerate((base, base * 1.68, base * 2.37, base * 3.06)):
        n = 10 + ring * 6
        for i in range(n):
            a = 2 * math.pi * i / n + now * (.25 if ring % 2 else -.18); px, py = cx + rr * math.cos(a), cy + rr * math.sin(a); wave = .5 + .5 * math.sin(now * 3.2 - ring * 1.1 - i * .22); col = c2 if ring == int(now * 1.2) % 4 and wave > .58 else c1; rad = 1 if wave < .35 else 2
            d.ellipse([px - rad, py - rad, px + rad, py + rad], fill=_with_alpha(col, .25 + .62 * wave))
    d.ellipse([cx - 4, cy - 4, cx + 4, cy + 4], fill=_with_alpha(c2, .85))


def deco_pixel_computer(layer, d, box, c1, c2, wd):
    """经典麦金塔：独立小尺寸像素电脑图标，含闪烁终端光标与软盘，不铺满画面。"""
    x, y, w, h = box; now = _anim_time(15) * float(wd.get("speed", 1)); u = max(2, min(w // 14, h // 8)); gw, gh = 14 * u, 8 * u; ox, oy = (w - gw) // 2, (h - gh) // 2
    def px(a, b, cw, ch, col): d.rectangle([ox + a * u, oy + b * u, ox + (a + cw) * u - 1, oy + (b + ch) * u - 1], fill=col)
    outline = _with_alpha(c1, .72); screen = _with_alpha(c2, .58)
    px(1, 0, 9, 6, outline); px(2, 1, 7, 4, _with_alpha(c1, .22)); px(2, 1, 7, 3, screen)
    px(3 if int(now * 2.2) % 2 else 4, 2, 2, 1, _with_alpha(c1, .95)); px(6, 3, 1, 1, _with_alpha(c2, .9))
    px(4, 6, 3, 1, outline); px(2, 7, 7, 1, _with_alpha(c1, .58))
    px(10, 2, 3, 4, outline); px(11, 3, 1, 1, _with_alpha(c2, .75)); px(11, 5, 1, 1, _with_alpha(c2, .75))


def deco_radar(layer, d, box, c1, c2, wd):
    """战术小队：圆形矢量雷达，旋转扫掠线、同心刻度与随机目标点。"""
    x, y, w, h = box; now = _anim_time(15) * float(wd.get("speed", 1)); standalone = wd.get("_vector_widget"); cx, cy = (w * .5, h * .5) if standalone else (w * .88, h * .26); r = min(w, h) * (.43 if standalone else .20)
    for k in (1, .72, .44, .18): d.ellipse([cx - r * k, cy - r * k, cx + r * k, cy + r * k], outline=_with_alpha(c1, .28), width=1)
    d.line([(cx - r, cy), (cx + r, cy)], fill=_with_alpha(c1, .25), width=1); d.line([(cx, cy - r), (cx, cy + r)], fill=_with_alpha(c1, .25), width=1)
    ang = now * 1.65
    for j in range(12):
        a = ang - j * .045; d.line([(cx, cy), (cx + r * math.cos(a), cy + r * math.sin(a))], fill=_with_alpha(c2, (.42 * (1 - j / 12.0))), width=2 if j < 2 else 1)
    for i in range(4):
        a = i * 1.6 + .4; px, py = cx + r * (.52 + .1 * (i % 2)) * math.cos(a), cy + r * (.52 + .1 * (i % 2)) * math.sin(a); glow = max(0, math.cos((a - ang) % 6.283)); d.ellipse([px - 2, py - 2, px + 2, py + 2], fill=_with_alpha(c2, .25 + .65 * glow))


def deco_orbit(layer, d, box, c1, c2, wd):
    """矢量轨道仪：椭圆轨道缓缓转动扫光，星舰光点沿轨道运行。"""
    x, y, w, h = box
    now, speed = _anim_time(15), max(.05, float(wd.get("speed", 1.0)))
    cx, cy = w / 2.0, h / 2.0
    rings = max(1, min(5, int(wd.get("count", 3))))
    base = c1
    for k in range(rings):
        rx, ratio = w * (.21 + k * .115), .34 + k * .035
        ry, tilt = rx * ratio, -.48 + k * .31
        ct, st = math.cos(tilt), math.sin(tilt)

        def point(theta, rx=rx, ry=ry, ct=ct, st=st):
            ex, ey = rx * math.cos(theta), ry * math.sin(theta)
            return cx + ex * ct - ey * st, cy + ex * st + ey * ct

        pts = [point(2 * math.pi * j / 56) for j in range(57)]
        d.line(pts, fill=_with_alpha(base, .34 + .10 * (k == 0)), width=1)
        direction = 1 if k % 2 == 0 else -1
        phase = now * speed * (.46 + k * .17) * direction + k * 1.7
        # 一小段渐亮拖尾沿轨道追着光点，既有速度感又能看出椭圆透视。
        tail = 16
        for j in range(tail, -1, -1):
            t = phase - direction * j * .034
            px, py = point(t)
            alpha = int(c2[3] * (1.0 - j / (tail + 1.0)) ** 1.8)
            if alpha >= 3:
                d.ellipse([px - 1, py - 1, px + 1, py + 1], fill=c2[:3] + (alpha,))
        px, py = point(phase)
        glow_r = 4 + (k == 0)
        peak = int(c2[3] // 8) * 8
        if peak >= 8 and w >= px + glow_r + 1 and h >= py + glow_r + 1:
            layer.alpha_composite(_glow_sprite(glow_r, c2[:3], peak, 2.1), (int(px - glow_r), int(py - glow_r)))
        d.ellipse([px - 1.5, py - 1.5, px + 1.5, py + 1.5], fill=c2[:3] + (255,))
    # 中央恒星是矢量轨道仪的视觉锚点。
    core_r = max(3, min(w, h) // 38)
    if w > core_r * 2 and h > core_r * 2:
        layer.alpha_composite(_glow_sprite(core_r * 2, c2[:3], int(c2[3] // 4) * 3, 2.2), (int(cx - core_r * 2), int(cy - core_r * 2)))
        d.ellipse([cx - core_r, cy - core_r, cx + core_r, cy + core_r], fill=(255, 250, 236, min(255, c2[3])))


def deco_sparkles(layer, d, box, c1, c2, wd):
    """轻快舞台里的四角星闪光：交替亮起、轻微漂浮，像演出中的镭射灯。"""
    x, y, w, h = box
    rnd, now = random.Random(int(wd.get("seed", 64))), _anim_time(15)
    speed = max(.05, float(wd.get("speed", 1.0)))
    for i in range(int(wd.get("count", 12))):
        col = c1 if i % 2 == 0 else c2
        bx, by = rnd.uniform(.045, .955), rnd.uniform(.06, .94)
        base_r, phase = rnd.uniform(3.2, 7.5) * max(.5, float(wd.get("radius", 1.0))), rnd.random() * 6.283
        freq, drift, amp = rnd.uniform(.9, 2.25) * speed, rnd.uniform(.3, .8) * speed, rnd.uniform(2, 8)
        wave = .5 + .5 * math.sin(now * freq + phase)
        strength = wave ** 1.8
        if strength < .10:
            continue
        px, py = bx * w + math.sin(now * drift + phase) * amp, by * h + math.cos(now * drift * .8 + phase) * amp * .65
        r = base_r * (.30 + .70 * strength)
        pts = star_points(px, py, r, r * .19, 4, rot=-90)
        fill = col[:3] + (int(col[3] * strength),)
        d.polygon(pts, fill=fill)
        if strength > .58:
            core = max(1.0, r * .17)
            d.ellipse([px - core, py - core, px + core, py + core], fill=(255, 255, 255, int(235 * strength)))


def deco_chip(layer, d, box, c1, c2, wd):
    """原创矢量处理器图标：封装、引脚、电路走线与沿核心奔跑的光点。"""
    x, y, w, h = box
    now = _anim_time(12)
    s = max(12.0, min(w * .58, h * .58))
    left, top = (w - s) / 2.0, (h - s) / 2.0
    right, bottom = left + s, top + s
    pin, line_w = max(3.0, s * .14), max(1, int(round(min(w, h) / 45.0)))
    n = max(4, min(7, int(s / 8)))
    pitch = s / (n + 1)
    for i in range(1, n + 1):
        p = left + i * pitch
        q = top + i * pitch
        # 四边引脚；隔一个引脚延伸成折线走线并以焊盘圆点收尾。
        d.line([(p, top), (p, top - pin)], fill=c1[:3] + (min(255, int(c1[3] * .82)),), width=line_w)
        d.line([(p, bottom), (p, bottom + pin)], fill=c1[:3] + (min(255, int(c1[3] * .82)),), width=line_w)
        d.line([(left, q), (left - pin, q)], fill=c1[:3] + (min(255, int(c1[3] * .82)),), width=line_w)
        d.line([(right, q), (right + pin, q)], fill=c1[:3] + (min(255, int(c1[3] * .82)),), width=line_w)
        if i % 2 == 1:
            ext = max(pin * 1.2, min(w - right - pin, h - bottom - pin) * .50)
            if top - pin - ext > 0:
                d.line([(p, top - pin), (p, top - pin - ext)], fill=_with_alpha(c2, .72), width=line_w)
                d.ellipse([p - 1.5, top - pin - ext - 1.5, p + 1.5, top - pin - ext + 1.5], fill=c2[:3] + (int(c2[3] * .9),))
            if bottom + pin + ext < h:
                d.line([(p, bottom + pin), (p, bottom + pin + ext)], fill=_with_alpha(c1, .68), width=line_w)
                d.ellipse([p - 1.5, bottom + pin + ext - 1.5, p + 1.5, bottom + pin + ext + 1.5], fill=c1[:3] + (int(c1[3] * .9),))
    d.rounded_rectangle([left, top, right, bottom], radius=max(2, int(s * .09)), fill=_with_alpha(c1, .13), outline=c1, width=max(1, line_w + 1))
    inset = max(2.0, s * .19)
    die = (left + inset, top + inset, right - inset, bottom - inset)
    d.rounded_rectangle(die, radius=max(1, int(s * .05)), fill=_with_alpha(c2, .12), outline=c2, width=max(1, line_w))
    x0, y0, x1, y1 = die
    side = max(1.0, x1 - x0)
    travel = (now * .27) % 1.0
    phase, edge = (travel * 4.0, int(travel * 4.0))
    u = phase - edge
    px, py = ((x0 + u * side, y0), (x1, y0 + u * side), (x1 - u * side, y1), (x0, y1 - u * side))[edge]
    r = max(2, int(s * .055))
    layer.alpha_composite(_glow_sprite(r, c2[:3], max(8, int(c2[3] // 16) * 16), 1.8), (int(px - r), int(py - r)))
    d.ellipse([px - 1.3, py - 1.3, px + 1.3, py + 1.3], fill=(255, 255, 255, 245))


def deco_gpu_card(layer, d, box, c1, c2, wd):
    """原创矢量显卡图标：双风扇旋转、金属挡板、供电接口与金手指。"""
    x, y, w, h = box
    now, speed = time.monotonic(), max(.1, float(wd.get("speed", 1.0)))
    bx0, by0, bx1, by1 = w * .095, h * .105, w * .985, h * .785
    body_h = by1 - by0
    d.rounded_rectangle([bx0, by0, bx1, by1], radius=max(3, int(body_h * .15)), fill=_with_alpha(c1, .14), outline=c1, width=max(1, int(round(min(w, h) / 52))))
    line_w = max(1, int(round(min(w, h) / 58)))
    # 左侧金属挡板与上方供电接口。
    d.line([(w * .055, by0 - body_h * .06), (w * .055, by1 + body_h * .10)], fill=c1[:3] + (min(255, int(c1[3] * .9)),), width=line_w + 1)
    d.rectangle([w * .19, by0 - body_h * .075, w * .30, by0], fill=_with_alpha(c1, .55), outline=_with_alpha(c1, .85))
    # 底部 PCIe 金手指：短条交替形成齿状。
    fy0, fy1 = by1 + body_h * .055, by1 + body_h * .145
    fy1 = min(h - 1, fy1)
    fingers = max(9, int(w * .16))
    for i in range(fingers):
        fx = w * .22 + i * (w * .52 / fingers)
        if i in (3, fingers // 2, fingers - 4):
            continue  # 防呆缺口
        d.rectangle([fx, fy0, fx + max(1.0, w * .017), fy1], fill=_with_alpha(c2, .82))
    # 双风扇：旋转叶片是真正的逐帧矢量线段，不是位图贴纸。
    cy = (by0 + by1) / 2.0
    radius = min(body_h * .515, w * .148)
    for fan, cx in enumerate((w * .355, w * .665)):
        d.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], outline=c2, width=max(2, line_w + 1))
        d.ellipse([cx - radius * .86, cy - radius * .86, cx + radius * .86, cy + radius * .86], outline=_with_alpha(c1, .40), width=1)
        angle0 = now * 5.2 * speed * (1 if fan == 0 else -1.12)
        for blade in range(7):
            a = angle0 + blade * 2 * math.pi / 7
            pts = [(cx + radius * .30 * math.cos(a), cy + radius * .30 * math.sin(a)),
                   (cx + radius * .80 * math.cos(a + .34), cy + radius * .80 * math.sin(a + .34)),
                   (cx + radius * .76 * math.cos(a + .68), cy + radius * .76 * math.sin(a + .68)),
                   (cx + radius * .42 * math.cos(a + .37), cy + radius * .42 * math.sin(a + .37))]
            d.polygon(pts, fill=_with_alpha(c2, .22 + .10 * (blade % 2)), outline=_with_alpha(c2, .82))
        d.ellipse([cx - radius * .20, cy - radius * .20, cx + radius * .20, cy + radius * .20], fill=_with_alpha(c2, .82), outline=c1)
    # 右上角若隐若现的呼吸指示灯。
    led = w * .84, by0 + body_h * .13
    pulse = int(c2[3] * (.35 + .65 * (.5 + .5 * math.sin(now * 4.2 * speed))))
    d.ellipse([led[0] - 1.5, led[1] - 1.5, led[0] + 1.5, led[1] + 1.5], fill=(255, 255, 255, max(40, pulse)))


DECOS = {"rays": deco_rays, "glow": deco_glow, "aurora": deco_aurora, "orb": deco_orb, "stars": deco_stars, "spiral": deco_spiral,
         "ink_bamboo": deco_ink_bamboo, "light_disc": deco_light_disc, "star_burst": deco_star_burst, "gears": deco_gears, "dot_glyph": deco_dot_glyph,
         "pixel_computer": deco_pixel_computer, "radar": deco_radar, "grid": deco_grid, "dot_matrix": deco_dot_matrix, "scanlines": deco_scanlines, "hex": deco_hex, "crosshair": deco_crosshair,
         "stripes": deco_stripes, "speedlines": deco_speedlines, "skyline": deco_skyline, "checker": deco_checker,
         "camo": deco_camo, "chevrons": deco_chevrons, "leaf": deco_leaf,
         "motes": deco_motes, "fireflies": deco_fireflies, "embers": deco_embers, "glint": deco_glint,
         "neon_rails": deco_neon_rails, "scanbeam": deco_scanbeam, "starfield": deco_starfield, "orbit": deco_orbit,
         "sparkles": deco_sparkles, "chip": deco_chip, "gpu_card": deco_gpu_card, "matrix_rain": deco_matrix_rain}


# ---------------------------------------------------------------- fabricante de CPU/GPU

BRANDS = {  # cores das marcas para o selo desenhado
    "AMD": {"bg": (0, 0, 0, 255), "fg": (255, 255, 255, 255), "accent": (237, 28, 36, 255), "word": "AMD"},
    "NVIDIA": {"bg": (118, 185, 0, 255), "fg": (0, 0, 0, 255), "accent": (255, 255, 255, 255), "word": "NVIDIA"},
    "Intel": {"bg": (0, 104, 181, 255), "fg": (255, 255, 255, 255), "accent": (0, 199, 253, 255), "word": "intel"},
}


def is_dark(skin):
    """Fundo escuro quando o texto da skin é claro."""
    c = skin.get("text", "#ffffff").lstrip("#")
    try:
        r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return True
    return (0.299 * r + 0.587 * g + 0.114 * b) > 128


@lru_cache(maxsize=8)
def _brand_mask(vendor):
    """由官方 SVG 路径预渲染的高分辨率透明蒙版（1024 px 宽）。"""
    path = os.path.join(ASSETS_DIR, "brands", vendor.lower() + ".png")
    try:
        return Image.open(path).convert("L")
    except OSError:
        return None


def _paste_brand_mask(tile, vendor, color, max_w, max_h, cx, cy):
    mask = _brand_mask(vendor)
    if mask is None:
        return False
    ratio = min(max_w / mask.width, max_h / mask.height)
    dw, dh = max(1, int(round(mask.width * ratio))), max(1, int(round(mask.height * ratio)))
    alpha = mask.resize((dw, dh), Image.Resampling.LANCZOS)
    colored = Image.new("RGBA", (dw, dh), color)
    colored.putalpha(alpha)
    tile.alpha_composite(colored, (int(round(cx - dw / 2)), int(round(cy - dh / 2))))
    return True


def _vector_brand(layer, box, vendor, font_fn, style, dark_bg):
    """官方 AMD / NVIDIA / Intel 矢量轮廓 + 实时色彩、流光或环绕动画。"""
    x, y, w, h = box
    scale = 4
    sw, sh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    tile = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    td = ImageDraw.Draw(tile)

    def box4(a, b_x, c, e):
        return [a * scale, b_x * scale, c * scale, e * scale]

    badge = style == "badge"
    now = _anim_time(15)  # 矢量徽标的呼吸、流光与环绕光点按 15 帧更新，避免与走势图争抢串口带宽
    if vendor == "AMD":
        beat = .5 + .5 * math.sin(now * 4.2)
        bright = int(236 + 19 * beat)
        logo_color = (bright, bright, min(255, bright + 2), 255) if badge or dark_bg else (23, 23, 27, 255)
        if badge:
            td.rounded_rectangle(box4(0, 0, w - .15, h - .15), radius=max(1.5, h * .08) * scale, fill=(7, 8, 10, 250))
        _paste_brand_mask(tile, vendor, logo_color, sw * .79, sh * .48, sw / 2, sh * .43)
        if badge:
            red = (int(218 + 37 * beat), int(18 + 38 * beat), int(28 + 26 * beat), 255)
            td.rounded_rectangle(box4(h * .20, h * .79, w - h * .20, h * .87), radius=max(1, h * .04) * scale, fill=(112, 16, 22, 255))
            total = w - h * .40
            span = total * .25
            travel = .5 + .5 * math.sin(now * 2.6)
            gx = h * .20 + travel * (total - span)
            td.rounded_rectangle(box4(gx, h * .79, gx + span, h * .87), radius=max(1, h * .04) * scale, fill=red)
    elif vendor == "NVIDIA":
        pulse = .5 + .5 * math.sin(now * 3.4)
        green = (int(108 + 27 * pulse), int(175 + 32 * pulse), 0, 255)
        if badge:
            td.rounded_rectangle(box4(0, 0, w - .15, h - .15), radius=max(1.5, h * .07) * scale, fill=(7, 10, 6, 250))
            total = w * .76
            span = total * .26
            travel = .5 + .5 * math.sin(now * 2.8)
            gx = w * .12 + travel * (total - span)
            td.rounded_rectangle(box4(w * .12, h * .83, w * .88, h * .90), radius=max(1, h * .035) * scale, fill=(34, 68, 8, 255))
            td.rounded_rectangle(box4(gx, h * .83, gx + span, h * .90), radius=max(1, h * .035) * scale, fill=green)
            _paste_brand_mask(tile, vendor, green, sw * .62, sh * .68, sw / 2, sh * .42)
        else:
            _paste_brand_mask(tile, vendor, green if dark_bg else (63, 63, 70, 255), sw * .90, sh * .82, sw / 2, sh / 2)
    elif vendor == "Intel":
        blue = (0, 104, 181, 255)
        cyan = (0, 199, 253, 255)
        light = int(232 + 18 * (.5 + .5 * math.sin(now * 3.0)))
        if badge:
            td.rounded_rectangle(box4(0, 0, w - .15, h - .15), radius=max(1.5, h * .07) * scale, fill=blue)
            ring = (0, 151, 222, 150)
            td.ellipse(box4(w * .075, h * .07, w - w * .075, h - h * .07), outline=ring, width=max(1, int(sh * .025)))
            angle = now * 1.9
            rx, ry = w * .425, h * .43
            px, py = w * .5 + rx * math.cos(angle), h * .5 + ry * math.sin(angle)
            r = max(1.1, h * .058)
            td.ellipse(box4(px - r, py - r, px + r, py + r), fill=cyan)
            td.ellipse(box4(px - r * .42, py - r * .42, px + r * .42, py + r * .42), fill=(235, 250, 255, 255))
            _paste_brand_mask(tile, "Intel", (light, light, 255, 255), sw * .73, sh * .52, sw / 2, sh * .48)
        else:
            _paste_brand_mask(tile, "Intel", cyan if dark_bg else blue, sw * .92, sh * .76, sw / 2, sh / 2)
    else:
        return None
    result = tile.resize((max(1, int(round(w))), max(1, int(round(h)))), Image.Resampling.LANCZOS)
    layer.alpha_composite(result, (int(round(x)), int(round(y))))
    return result.width, result.height


def draw_brand_badge(layer, d, box, vendor, font_fn, style="badge", dark_bg=True):
    x, y, w, h = box
    if vendor in ("AMD", "NVIDIA", "Intel"):
        return _vector_brand(layer, box, vendor, font_fn, style, dark_bg)
    b = BRANDS.get(vendor, {"bg": (60, 60, 70, 255), "fg": (255, 255, 255, 255), "accent": (150, 150, 160, 255),
                            "word": vendor or "?"})
    fnt = font_fn("arialbd.ttf" if vendor != "Intel" else "segoeuib.ttf", max(8, int(h * 0.62)))
    if style == "badge":
        d.rounded_rectangle([x, y, x + w - 1, y + h - 1], radius=max(2, h // 10), fill=b["bg"])
        d.rectangle([x + h * 0.25, y + h - max(2, h // 9) - h * 0.12, x + w - h * 0.25, y + h - h * 0.12],
                    fill=b["accent"])
        fg = b["fg"]
    else:  # só o nome, na cor da marca
        fg = b["bg"] if vendor != "AMD" else b["accent"]
    l, t, r, bt = d.textbbox((0, 0), b["word"], font=fnt)
    d.text((x + (w - (r - l)) / 2 - l, y + (h - (bt - t)) / 2 - t - h * 0.04), b["word"], font=fnt, fill=fg)
    return w, h
