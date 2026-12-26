"""横屏 800×480 → 竖屏 480×800 的自动重排。

不改变数据含义，只把同一组控件按卡片重新排版：有底板的卡片连同内部文字/仪表
作为整体移动；大卡片铺满整行，小卡片双列错落；没有底板的设计按纵向画布拉伸间距。
原横屏配置由调用方另存，切回横屏时可无损恢复。
"""
import copy

LAND_W, LAND_H = 800, 480
PORT_W, PORT_H = 480, 800
MARGIN, GAP = 16, 12
LAYOUT_VERSION = 2


def _is_container(w):
    return w.get("type") == "panel" and float(w.get("w", 0)) >= 90 and float(w.get("h", 0)) >= 50


def _bbox(items):
    x0 = min(float(w.get("x", 0)) for w in items)
    y0 = min(float(w.get("y", 0)) for w in items)
    x1 = max(float(w.get("x", 0)) + float(w.get("w", 1)) for w in items)
    y1 = max(float(w.get("y", 0)) + float(w.get("h", 1)) for w in items)
    return x0, y0, max(1.0, x1 - x0), max(1.0, y1 - y0)


def _scale_widget(widget, origin_x, origin_y, new_x, new_y, sx, sy, font_scale):
    nw = copy.deepcopy(widget)
    nw["x"] = int(round(new_x + (float(widget.get("x", 0)) - origin_x) * sx))
    nw["y"] = int(round(new_y + (float(widget.get("y", 0)) - origin_y) * sy))
    nw["w"] = max(1, int(round(float(widget.get("w", 1)) * sx)))
    nw["h"] = max(1, int(round(float(widget.get("h", 1)) * sy)))
    if widget.get("size") is not None:
        nw["size"] = max(9, int(round(float(widget["size"]) * font_scale)))
    if widget.get("radius") is not None:
        nw["radius"] = max(0, int(round(float(widget["radius"]) * min(sx, sy))))
    if widget.get("thickness") is not None:
        nw["thickness"] = max(1, int(round(float(widget["thickness"]) * min(sx, sy))))
    if widget.get("gap") is not None:
        nw["gap"] = max(0, int(round(float(widget["gap"]) * min(sx, sy))))
    if widget.get("outline_width") is not None:
        nw["outline_width"] = max(1, int(round(float(widget["outline_width"]) * min(sx, sy))))
    return nw


def _render_component(component, new_x, new_y, sx, sy, font_scale=None):
    font_scale = sy if font_scale is None else font_scale
    c = component
    out = [_scale_widget(w, c["x"], c["y"], new_x, new_y, sx, sy, font_scale) for w in c["items"]]
    # 横屏版式里个别文字原本就比卡片底板宽十几像素；缩放后把子控件收回卡片安全边界，避免竖屏贴边或被裁。
    left, top = int(round(new_x)), int(round(new_y))
    right, bottom = int(round(new_x + c["w"] * sx)), int(round(new_y + c["h"] * sy))
    for w in out:
        if w["x"] + w["w"] > right:
            w["x"] = max(left, right - w["w"])
        if w["x"] < left:
            w["x"] = left
        if w["y"] + w["h"] > bottom:
            w["y"] = max(top, bottom - w["h"])
        if w["y"] < top:
            w["y"] = top
    return out


def _fill_height(widgets, total_h, font_cap=1.22):
    """利用竖屏剩余高度：拉高卡片与控件框、舒展留白，字号温和增大，避免上下大片空白。"""
    avail_h = PORT_H - 2 * MARGIN
    if total_h > avail_h + .5:
        # 极少数混合通栏布局会略高于可用高度：整体轻微压缩，保证上下都保留 16 px 安全边距。
        squeeze = avail_h / total_h
        for w in widgets:
            w["y"] = int(round(MARGIN + float(w.get("y", 0)) * squeeze))
            w["h"] = max(1, int(round(float(w.get("h", 1)) * squeeze)))
            if w.get("size") is not None:
                w["size"] = max(8, int(round(float(w["size"]) * max(.86, squeeze))))
        return widgets
    grow = min(3.0, avail_h / max(1.0, total_h))
    if grow >= 1.0:
        # 双列卡片横向空间较紧，字号只温和增加，主要把高度分配给卡片内留白。
        font_grow = min(grow, font_cap)
        radius_grow = min(grow, 1.12)
        residual = max(0.0, (avail_h - total_h * grow) / 2)
        for w in widgets:
            w["y"] = int(round(MARGIN + residual + float(w.get("y", 0)) * grow))
            w["h"] = max(1, int(round(float(w.get("h", 1)) * grow)))
            if w.get("size") is not None:
                w["size"] = max(9, int(round(float(w["size"]) * font_grow)))
            if w.get("radius") is not None:
                w["radius"] = max(0, int(round(float(w["radius"]) * radius_grow)))
        return widgets
    return widgets


def _fallback_stretch(widgets):
    """没有卡片底板的留白/音乐/极简设计：宽度等比缩到 448，纵向间距舒展到 720。"""
    sx = (PORT_W - 2 * MARGIN) / LAND_W
    sy = min((PORT_H - 2 * MARGIN) / LAND_H, 1.5)
    out = _render_component({"x": 0, "y": 0, "w": LAND_W, "h": LAND_H, "items": widgets}, MARGIN, MARGIN, sx, sy, font_scale=sx)
    # 相对纵轴从页顶起算，便于统一把剩余高度分配给卡片与间距。
    for w in out:
        w["y"] -= MARGIN
    top = min(w["y"] for w in out)
    bottom = max(w["y"] + w["h"] for w in out)
    for w in out:
        w["y"] -= top
    return _fill_height(out, max(1.0, bottom - top))


def portrait_widgets(widgets):
    """返回新的竖屏控件列表；输入保持不可变。"""
    widgets = copy.deepcopy(list(widgets or ()))
    if not widgets:
        return widgets
    containers = [w for w in widgets if _is_container(w)]
    if not containers:
        return _fallback_stretch(widgets)

    # 每个底板是一个卡片组件；把位于其中的文本、仪表、曲线等归入同一卡片。
    comps = [{"x": float(c.get("x", 0)), "y": float(c.get("y", 0)), "w": float(c.get("w", 1)),
              "h": float(c.get("h", 1)), "items": [c]} for c in containers]
    free = []
    for w in widgets:
        if _is_container(w):
            continue
        cx, cy = float(w.get("x", 0)) + float(w.get("w", 1)) / 2, float(w.get("y", 0)) + float(w.get("h", 1)) / 2
        owners = [i for i, c in enumerate(comps) if c["x"] - 1 <= cx <= c["x"] + c["w"] + 1 and c["y"] - 1 <= cy <= c["y"] + c["h"] + 1]
        if owners:
            comps[min(owners, key=lambda i: comps[i]["w"] * comps[i]["h"])]["items"].append(w)
        else:
            free.append(w)

    # 底板之外的音乐律动、标题等按纵向相邻关系合成自由块。
    if free:
        groups, current, bottom = [], [], None
        for w in sorted(free, key=lambda q: (float(q.get("y", 0)), float(q.get("x", 0)))):
            y0, y1 = float(w.get("y", 0)), float(w.get("y", 0)) + float(w.get("h", 1))
            if current and y0 > bottom + 10:
                groups.append(current); current = []
            current.append(w); bottom = max(bottom or y1, y1)
        if current:
            groups.append(current)
        for group in groups:
            x, y, cw, ch = _bbox(group)
            comps.append({"x": x, "y": y, "w": cw, "h": ch, "items": group})

    comps.sort(key=lambda c: (c["y"], c["x"]))
    # 很宽的主视觉与矮而宽的状态条铺满整行；其余卡片参与一列/双列决策。
    # 原来位于页面顶部的通栏是标题/信息栏，应放在竖屏最上面，底部通栏仍放最下面。
    def is_wide(c):
        if c["w"] >= 560 or (c["w"] >= 360 and c["h"] <= 115):
            return True
        # 游戏页常见的中央主仪表（约 400 px 宽）夹在两张约 170 px 的侧卡之间：
        # 竖屏把主仪表作为顶部整行主视觉，两张侧卡在下方面板并排，避免一列很高一列空半屏。
        others = [o["w"] for o in comps if o is not c]
        return bool(others) and c["w"] >= 360 and c["w"] / max(1.0, min(others)) >= 1.75

    wide = [c for c in comps if is_wide(c)]
    regular = [c for c in comps if not is_wide(c)]
    wide_top = [c for c in wide if c["y"] < 80]
    wide_bottom = [c for c in wide if c["y"] >= 80]
    avail_h = PORT_H - 2 * MARGIN
    out = []

    def layout_wide(group):
        rows, y = [], 0.0
        for c in group:
            sx = (PORT_W - 2 * MARGIN) / c["w"]
            rows.append((c, MARGIN, y, sx, sx))
            y += c["h"] * sx + GAP
        return rows, max(0.0, y - GAP) if rows else 0.0

    top_layout, top_h = layout_wide(wide_top)
    bottom_layout, bottom_h = layout_wide(wide_bottom)
    reg_avail = avail_h - top_h - bottom_h
    if regular:
        reg_avail -= GAP * ((1 if top_layout else 0) + (1 if bottom_layout else 0))

    y_cursor = 0.0
    for c, x, relative_y, sx, sy in top_layout:
        out += _render_component(c, x, y_cursor + relative_y, sx, sy)
    y_cursor += top_h + (GAP if top_layout and (regular or bottom_layout) else 0)
    regular_top = y_cursor

    chosen = None
    if regular:
        # 方案 A：单列铺宽。适合 2–4 张大卡片；若总高超出，只在可读范围内压缩纵向。
        max_w = max(c["w"] for c in regular)
        sx = min((PORT_W - 2 * MARGIN) / max_w, 1.25)
        raw_h = sum(c["h"] * sx for c in regular)
        gaps = GAP * (len(regular) - 1)
        sy = min(sx, (reg_avail - gaps) / max(1.0, raw_h))
        if sy >= .72:
            chosen = ("one", sx, sy, None)
        else:
            chosen = ("two", None, None, None)

    reg_h = 0.0
    if chosen and chosen[0] == "one":
        _, sx, sy, _ = chosen
        y = 0.0
        for c in regular:
            # 每张卡片在单列中尽量铺满宽度；特别窄的小卡限制横向拉伸，保持字形比例。
            sx_i = min((PORT_W - 2 * MARGIN) / c["w"], 1.6)
            w = c["w"] * sx_i
            x = (PORT_W - w) / 2
            out += _render_component(c, x, regular_top + y, sx_i, sy)
            y += c["h"] * sy + GAP
        reg_h = y - GAP
    elif regular:
        # 方案 B：双列错落，把每张卡片放入当前更矮的一列，保留原始纵向阅读顺序。
        col_w = (PORT_W - 2 * MARGIN - GAP) / 2
        cols = [[], []]
        heights = [0.0, 0.0]
        specs = []
        for c in regular:
            sx = col_w / c["w"]
            sy = min(max(sx, .74), 1.10)
            col = 0 if heights[0] <= heights[1] else 1
            y = heights[col] + (GAP if cols[col] else 0)
            specs.append((c, col, sx, sy, y))
            h = c["h"] * sy
            cols[col].append(h)
            heights[col] = y + h
        max_h = max(heights)
        shrink = min(1.0, reg_avail / max_h) if reg_avail > 0 else .5
        shrink = max(.58, shrink)
        heights = [0.0, 0.0]
        for c, col, sx, sy, _ in specs:
            sy2 = sy * shrink
            y = heights[col] + (GAP if cols[col] else 0)
            x = MARGIN + col * (col_w + GAP)
            out += _render_component(c, x, regular_top + y, sx, sy2)
            h = c["h"] * sy2
            cols[col].append(h)
            heights[col] = y + h
        reg_h = max(heights)

    y_cursor += reg_h + (GAP if regular and bottom_layout else 0)
    bottom_top = y_cursor
    for c, x, relative_y, sx, sy in bottom_layout:
        out += _render_component(c, x, bottom_top + relative_y, sx, sy)
    if bottom_layout:
        total_h = bottom_top + bottom_h
    elif regular:
        total_h = regular_top + reg_h
    else:
        total_h = top_h
    total_h = max(0.0, total_h)
    # 不留大片空白：把剩余高度分摊到卡片高度、控件框和纵向间距上。
    return _fill_height(out, total_h, font_cap=1.08 if chosen and chosen[0] == "two" else 1.22)


def fit_text_widgets(widgets, skin=None, values=None):
    """竖屏收尾：用实际字体量宽度，单独缩小过宽的文本字号，保证不越过卡片或画布边缘。"""
    import renderer

    skin, values = skin or {}, values or {}
    for w in widgets:
        if w.get("type") != "text" or w.get("hidden"):
            continue
        raw = w.get("text", "")
        if not renderer.template_available(raw, values):
            continue
        text = renderer.fill_template(raw, values)
        fname = w.get("font", "msyh.ttc")
        if isinstance(fname, str) and fname.startswith("$"):
            fname = skin.get(fname[1:]) or renderer.FONT_DEFAULTS.get(fname[1:], fname)
        fname = renderer.effective_font_name(fname)
        size = max(9, int(w.get("size", 24)))
        text = renderer.normalize_units(text, fname)
        need = max((renderer.mixed_text_width(line, fname, size) for line in str(text).split("\n")), default=0.0)
        available = max(1.0, float(w.get("w", 1)) - max(2.0, size * .07))
        if need > available:
            w["size"] = max(8, int(size * available / need))
    return widgets
