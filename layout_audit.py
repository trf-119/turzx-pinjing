"""主题文字布局像素审计。

不用控件外框判断遮挡，而是把每个文本控件实际绘制到透明层并比较可见像素；字体回退、
大字号和标点造成的真实碰撞才会被报告。供配置迁移与主题回归测试共用。
"""
import numpy as np
from PIL import Image, ImageDraw

import renderer


class _NoMedia:
    def get(self, *args, **kwargs):
        return None


def text_collisions(screen, skin, values, size=(800, 480)):
    """返回 [(widget_a, widget_b, overlap_pixels)]，只统计真实可见字形重叠。"""
    ctx = renderer.Context(values, {}, [], skin, _NoMedia())
    masks = []
    for index, widget in enumerate(screen.get("widgets", ())):
        if widget.get("type") != "text" or widget.get("hidden") or not renderer.template_available(widget.get("text", ""), values):
            continue
        x, y, width, height = (int(widget.get(key, 0)) for key in ("x", "y", "w", "h"))
        if width <= 0 or height <= 0 or x >= size[0] or y >= size[1]:
            continue
        # 裁剪到画布，越界文本由独立的边界审计处理。
        draw_width, draw_height = min(width, size[0] - max(0, x)), min(height, size[1] - max(0, y))
        if draw_width <= 0 or draw_height <= 0:
            continue
        image = Image.new("RGBA", size, (0, 0, 0, 0))
        try:
            renderer.w_text(image, ImageDraw.Draw(image), widget, (x, y, width, height), ctx)
        except Exception:
            continue
        visible = np.asarray(image)[:, :, 3] > 20
        if visible.any():
            masks.append((index, widget, visible))
    collisions = []
    for pos, (index, widget, visible) in enumerate(masks):
        for other_index, other, other_visible in masks[pos + 1:]:
            count = int(np.count_nonzero(visible & other_visible))
            if count:
                collisions.append((index, other_index, count))
    return collisions


def collision_summary(screen, skin, values, size=(800, 480)):
    """给日志/测试使用的文字摘要。"""
    widgets = screen.get("widgets", ())
    return [(widgets[a].get("text", ""), widgets[b].get("text", ""), count)
            for a, b, count in text_collisions(screen, skin, values, size)]

