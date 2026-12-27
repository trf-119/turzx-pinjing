"""自然语言生成主题：OpenAI 兼容接口 + 本地 Ollama，输出经过白名单校验。"""
import copy
import json
import re
import time
from urllib.parse import urlparse
from urllib.request import Request, urlopen

import renderer
import preset_designs
import screen_bg
import theme_ops
import themes
from themes import D
from version import VERSION

ALLOWED_EFFECTS = ("aurora", "grid", "scanbeam", "motes", "fireflies", "embers", "sparkles",
                   "starfield", "neon_rails", "hex", "dot_matrix")
PALETTE_KEYS = ("bg1", "bg2", "accent", "accent2", "text", "muted", "panel", "warn")


class AIThemeError(ValueError):
    pass


def _rgb(value, fallback):
    match = re.fullmatch(r"#([0-9a-fA-F]{6})([0-9a-fA-F]{2})?", str(value or "").strip())
    if not match:
        match = re.fullmatch(r"#([0-9a-fA-F]{6})([0-9a-fA-F]{2})?", str(fallback or "").strip())
        if not match:
            return (16, 20, 32), "D9"
    return tuple(int(match.group(1)[i:i + 2], 16) for i in (0, 2, 4)), (match.group(2) or "D9").upper()


def _hex(color, alpha=""):
    return "#" + "".join(f"{max(0, min(255, int(x))):02X}" for x in color[:3]) + (alpha or "")


def _luminance(color):
    values = []
    for value in color[:3]:
        c = value / 255.0
        values.append(c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4)
    return .2126 * values[0] + .7152 * values[1] + .0722 * values[2]


def _contrast(a, b):
    x, y = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (x + .05) / (y + .05)


def _recolor_decor(items, accent, accent2):
    out = []
    for original in items or []:
        if not isinstance(original, dict):
            continue
        item = copy.deepcopy(original)
        for key, color in (("color", accent), ("color2", accent2), ("bar", accent), ("muted", accent2)):
            if key in item and isinstance(item[key], str) and item[key].startswith("#"):
                alpha = item[key][7:9] if len(item[key]) == 9 else ""
                item[key] = color + alpha
        out.append(item)
    return out


def _effect_widget(style, accent, accent2):
    if style == "aurora":
        return D("aurora", 0, 0, 800, 480, accent + "70", accent2 + "60")
    if style == "grid":
        return D("grid", 0, 0, 800, 480, accent + "16", accent2 + "14", step=32, count=4)
    if style == "hex":
        return D("hex", 0, 0, 800, 480, accent + "16", accent2 + "10", step=26, seed=11)
    if style == "dot_matrix":
        return D("dot_matrix", 0, 0, 800, 480, accent + "20", accent2 + "12", step=14)
    if style == "neon_rails":
        return D("neon_rails", 2, 2, 796, 476, accent + "D0", accent2 + "D0", speed=.08, tail=128, count=2,
                 thickness=3, animated=True, overlay=True)
    if style == "scanbeam":
        return D("scanbeam", 0, 0, 800, 480, accent + "58", accent + "58", period=8.0, tail=5, thickness=1, animated=True)
    if style == "starfield":
        return D("starfield", 0, 0, 800, 480, accent + "E8", accent2 + "E8", count=48, speed=1.0, seed=77, animated=True)
    if style == "sparkles":
        return D("sparkles", 0, 0, 800, 480, accent + "F2", accent2 + "D8", count=14, radius=1.1, speed=1.0, seed=64,
                 animated=True, overlay=True)
    if style == "fireflies":
        return D("fireflies", 0, 0, 800, 480, accent + "FF", accent2 + "FF", count=13, radius=2.4, speed=.62, seed=42,
                 animated=True, overlay=True)
    if style == "embers":
        return D("embers", 0, 0, 800, 480, accent + "FF", accent2 + "FF", count=15, radius=2, speed=1.03, seed=88,
                 animated=True, overlay=True)
    return D("motes", 0, 0, 800, 480, accent + "E0", accent2 + "E0", count=12, radius=2, speed=.9, seed=21, animated=True)


def _available_fonts():
    try:
        return set(renderer.list_fonts())
    except Exception:
        return {"msyhbd.ttc", "msyh.ttc", "simhei.ttf", "simkai.ttf", "simfang.ttf"}


def sanitize_proposal(data, cfg):
    if not isinstance(data, dict):
        raise AIThemeError("AI 返回的主题不是 JSON 对象")
    active = cfg.get("settings", {}).get("active_theme_id")
    base_theme = str(data.get("base_theme") or active or "apple").strip().lower()
    if base_theme not in themes.PRESET_THEMES:
        base_theme = active if active in themes.PRESET_THEMES else "apple"
    base_skin = themes.builtin_skins().get(themes.PRESET_THEMES[base_theme]["skin"], {})
    palette_in = data.get("palette") if isinstance(data.get("palette"), dict) else {}
    palette = {}
    for key in PALETTE_KEYS:
        color, alpha = _rgb(palette_in.get(key), base_skin.get(key, "#101522"))
        # 只有面板允许透明度；强调色、文字色保持 #RRGGBB，后续拼接透明度后缀才可靠。
        palette[key] = _hex(color, alpha if key == "panel" else "")
    bg, _ = _rgb(palette["bg1"], "#101522")
    text, _ = _rgb(palette["text"], "#F5F5F7")
    muted, _ = _rgb(palette["muted"], "#A0A6B5")
    # 自动保证文本可读性，避免模型返回低对比配色。
    if _contrast(bg, text) < 4.5:
        palette["text"] = "#F7F8FC" if _luminance(bg) < .35 else "#111827"
        text, _ = _rgb(palette["text"], palette["text"])
    if _contrast(bg, muted) < 3.0:
        palette["muted"] = "#B9C0CE" if _luminance(bg) < .35 else "#4B5563"
    fonts = _available_fonts()
    font_title = str(data.get("font_title") or "")
    font_num = str(data.get("font_num") or "")
    font_title = font_title if font_title in fonts else base_skin.get("font_title", "msyhbd.ttc")
    font_num = font_num if font_num in fonts else base_skin.get("font_num", "msyhbd.ttc")
    effect = str(data.get("effect_style") or "").strip().lower()
    effect = effect if effect in ALLOWED_EFFECTS else ""
    name = " ".join(str(data.get("name") or "AI 主题").split())[:20] or "AI 主题"
    description = " ".join(str(data.get("description") or "由自然语言生成的定制主题").split())[:80]
    return {"name": name, "description": description, "base_theme": base_theme, "palette": palette,
            "font_title": font_title, "font_num": font_num, "effect_style": effect}


def _endpoint(settings):
    endpoint = str(settings.get("ai_endpoint") or "").strip()
    if not endpoint:
        raise AIThemeError("请先在“自定义主题 → AI 主题生成器”中填写 Ollama 或 OpenAI 兼容接口地址")
    parsed = urlparse(endpoint)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise AIThemeError("AI 接口地址必须是有效的 http/https URL")
    return endpoint


def _prompt(user_prompt, cfg):
    font_list = "、".join(sorted(_available_fonts()))
    bases = "、".join(f"{k}({v['name']})" for k, v in themes.PRESET_THEMES.items())
    return f"""你是电脑副屏 UI 设计师。根据用户描述生成一个主题提案，只返回一个 JSON 对象，不要 Markdown。
用户描述：{user_prompt}
只能从这些基础主题选择最接近的版式：{bases}
可用字体文件名：{font_list}
可选追加动态效果：{", ".join(ALLOWED_EFFECTS)}
JSON 格式：
{{"name":"中文主题名，最多12字","description":"一句话设计说明","base_theme":"apple","palette":{{"bg1":"#RRGGBB","bg2":"#RRGGBB","accent":"#RRGGBB","accent2":"#RRGGBB","text":"#RRGGBB","muted":"#RRGGBB","panel":"#RRGGBBAA","warn":"#RRGGBB"}},"font_title":"可用字体文件名","font_num":"可用字体文件名","effect_style":"可选效果或空字符串"}}
要求：配色有明确风格、背景较暗或文字有足够对比度；accent 与 accent2有层次；不要返回解释文字。"""


def request_proposal(prompt, cfg, timeout=90):
    prompt = " ".join(str(prompt or "").split())[:500]
    if len(prompt) < 4:
        raise AIThemeError("请输入至少 4 个字的主题描述")
    settings = cfg.get("settings", {})
    endpoint = _endpoint(settings)
    model = str(settings.get("ai_model") or "").strip()
    if not model:
        raise AIThemeError("请先在“自定义主题 → AI 主题生成器”中填写 AI 模型名称")
    payload = {"model": model, "temperature": 0.65, "stream": False,
               "messages": [{"role": "system", "content": "只输出严格 JSON，不添加 Markdown 代码块。"},
                            {"role": "user", "content": _prompt(prompt, cfg)}]}
    headers = {"Content-Type": "application/json", "User-Agent": f"TURZX-Pinjing/{VERSION}"}
    api_key = str(settings.get("ai_api_key") or "").strip()
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    request = Request(endpoint, data=json.dumps(payload).encode("utf8"), headers=headers, method="POST")
    try:
        with urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read(2_000_000).decode("utf8", errors="replace"))
    except Exception as exc:
        raise AIThemeError(f"AI 接口请求失败：{exc}") from exc
    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        # Ollama 原生 /api/chat 兼容格式
        try:
            content = body["message"]["content"]
        except (KeyError, TypeError) as exc:
            raise AIThemeError("AI 返回格式不兼容，需要 OpenAI 兼容 chat/completions 或 Ollama /api/chat") from exc
    text = str(content).strip()
    text = re.sub(r"^\x60\x60\x60(?:json)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*\x60\x60\x60$", "", text)
    try:
        data = json.loads(text)
    except ValueError as first_error:
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            raise AIThemeError("AI 没有返回有效 JSON") from first_error
        try:
            data = json.loads(match.group(0))
        except ValueError as exc:
            raise AIThemeError("AI 返回的 JSON 无法解析") from exc
    return sanitize_proposal(data, cfg)


def apply_proposal(cfg, raw_proposal):
    proposal = sanitize_proposal(raw_proposal, cfg)
    cfg = copy.deepcopy(cfg)
    base = proposal["base_theme"]
    existing_names = {meta["name"] for meta in themes.PRESET_THEMES.values()}
    existing_names.update(meta.get("name") for meta in cfg.get("custom_themes", {}).values())
    name, n = proposal["name"], 2
    while name in existing_names:
        suffix = f" {n}"
        name = proposal["name"][:20 - len(suffix)] + suffix
        n += 1
    cid = "custom_ai_" + str(int(time.time() * 1000))
    while cid in cfg.setdefault("custom_themes", {}):
        cid += "x"
    skin_name = theme_ops._unique_skin_name(cfg, name)
    skin = copy.deepcopy(themes.builtin_skins()[themes.PRESET_THEMES[base]["skin"]])
    skin.update(proposal["palette"])
    skin["font_title"], skin["font_num"] = proposal["font_title"], proposal["font_num"]
    skin["decor"] = _recolor_decor(skin.get("decor"), proposal["palette"]["accent"], proposal["palette"]["accent2"])
    effect = proposal["effect_style"]
    effect_widget = _effect_widget(effect, proposal["palette"]["accent"], proposal["palette"]["accent2"]) if effect else None
    if effect and not any(d.get("style") == effect for d in skin["decor"] if isinstance(d, dict)):
        # 供该自定义主题里没有独立背景装饰的新建屏幕使用。
        skin["decor"].append(copy.deepcopy(effect_widget))
    cfg["skins"][skin_name] = skin
    for screen in cfg.get("screens", []):
        owner = screen.get("theme_id")
        if owner in themes.PRESET_THEMES or owner in cfg["custom_themes"]:
            screen["enabled"] = False
    clones = []
    for i, source in enumerate(preset_designs.build_theme(base)):
        clone = copy.deepcopy(source)
        clone.pop("theme_role", None)
        clone.update(theme_id=cid, preset_id=f"{cid}_{source.get('preset_id') or i}", preset_version=1,
                     skin=skin_name, enabled=True)
        role = source.get("theme_role", "status")
        screen_bg.apply_screen_background(clone, base, role, f"ai_{cid}_{i}", base_palette=proposal["palette"])
        if effect_widget:
            # 带 bg_decor 的屏幕会忽略皮肤级装饰，因此追加动效必须写入每屏自己的背景层。
            layer = clone.get("bg_decor")
            if not isinstance(layer, list):
                layer = clone["bg_decor"] = []
            if not any(d.get("style") == effect and d.get("animated") for d in layer if isinstance(d, dict)):
                layer.append(copy.deepcopy(effect_widget))
        clones.append(clone)
    if not clones:
        raise AIThemeError("基础主题没有可用屏幕")
    cfg["custom_themes"][cid] = {"name": name, "skin": skin_name, "created": int(time.time()),
                                 "description": proposal["description"], "ai_generated": True, "base_theme": base}
    cfg["settings"]["skin"] = skin_name
    cfg["settings"]["active_theme_id"] = cid
    start = len(cfg["screens"])
    cfg["screens"].extend(clones)
    return {"config": cfg, "index": start, "id": cid, "proposal": proposal, "theme_name": name}
