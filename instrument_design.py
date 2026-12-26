"""副屏监控图形选择规则。

过长的走势图横向占据大量空间，却只有二十多像素高度，难以读出曲线细节。宽高比达到
10:1 时改用进度条；正常比例以及紧凑卡片中的曲线全部保留，不以变量类型或变化幅度
决定图形。自动量程进度条由渲染器按当前历史窗口峰值计算填充比例。
"""

MIN_PROGRESS_WIDTH = 180
MIN_PROGRESS_ASPECT = 10.0


def is_slow_capacity(value):
    value = str(value or "")
    return value in {"ram_percent", "gpu_mem_percent", "disk_percent"} or (
        value.endswith("_percent") and value.startswith(("ram_", "gpu_mem_", "disk_")))


def should_use_progress(widget):
    if not isinstance(widget, dict) or widget.get("type") != "graph":
        return False
    try:
        for key in ("x", "y", "w", "h"):
            float(widget.get(key, 0))
        width, height = float(widget.get("w", 0)), float(widget.get("h", 1))
    except (TypeError, ValueError):
        return False
    return width >= MIN_PROGRESS_WIDTH and width / max(1.0, height) >= MIN_PROGRESS_ASPECT


def progress_from_graph(graph):
    """把过长曲线收成同宽、居中、较薄的胶囊进度条，并保存可逆的原始配置。"""
    x, y, width, height = (float(graph.get(k, 0)) for k in ("x", "y", "w", "h"))
    thickness = max(10, min(14, round(height * .45)))
    bar = {
        "type": "bar", "value": graph.get("value"), "x": round(x),
        "y": round(y + (height - thickness) / 2), "w": max(1, round(width)),
        "h": thickness, "color": graph.get("color", "$accent"),
        "min": graph.get("min", 0), "max": graph.get("max", 100),
        "bg": graph.get("bg") or "#ffffff1c", "radius": max(3, thickness // 2 - 1),
        "_from_graph": dict(graph),
    }
    value = str(graph.get("value") or "")
    if graph.get("warn_at") is not None or value.endswith("_percent"):
        bar["warn_at"] = graph.get("warn_at", 90)
    for key in ("warn_color", "show_if", "hidden"):
        if key in graph:
            bar[key] = graph[key]
    return bar


def is_converted_progress(widget):
    if not isinstance(widget, dict) or widget.get("type") != "bar":
        return False
    if isinstance(widget.get("_from_graph"), dict):
        return True
    # 2.12.1 旧迁移没有写入来源字段；它生成的胶囊条具有以下固定签名。
    try:
        height = int(widget.get("h", 0))
        warn_at = int(float(widget.get("warn_at", 0) or 0))
        radius = int(float(widget.get("radius", -1)))
    except (TypeError, ValueError):
        return False
    return (is_slow_capacity(widget.get("value")) and widget.get("bg") == "#ffffff1c"
            and warn_at == 90 and radius == max(3, height // 2 - 1))


def restore_graph_from_progress(bar):
    source = bar.get("_from_graph")
    if not isinstance(source, dict) or source.get("type") != "graph":
        return None
    return dict(source)


def normalize_slow_wide_graphs(widgets):
    if not isinstance(widgets, list):
        return False
    changed = False
    for index, widget in enumerate(widgets):
        if should_use_progress(widget):
            widgets[index] = progress_from_graph(widget)
            changed = True
    return changed
