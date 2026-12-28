"""Motor: carrossel de telas, renderização e envio incremental para a tela TURZX."""
import copy
import json
import math
import os
import queue
import random
import re
import threading
import time

import numpy as np
import psutil
from PIL import Image, ImageChops

import defaults
import fps as fps_detect
import hourly_chime
import instrument_design
import layout_audit
import portrait as portrait_layout
import preset_designs
import renderer
import screen_bg
import themes
import turzx_screen
from audio import MusicAnalyzer
from media import MediaCache, convert_for_device, device_video_name
from paths import CONFIG_PATH, DEVICE_CACHE, MEDIA_DIR, ensure_data_dir, find_turzx_dir
from sensors import Sensors
from system_alerts import SystemAlarmCenter, build_warning as build_system_warning
from turzx_screen import HEIGHT, WIDTH, TurzxScreen
from weather import Weather

TILE = 16          # granularidade da detecção de mudanças (px)
MAX_RECTS = 8      # acima disso, envia um único retângulo englobando tudo
BAND = 160         # altura máxima de cada envio parcial (linhas)
# A large animation must not be painted as several disconnected islands in
# one logical frame. Above this many changed pixels, send one atomic region.
LARGE_UPDATE_AREA = WIDTH * HEIGHT * 15 // 100

ROTATIONS = {  # orientação lógica -> (tamanho lógico, rotação para o buffer nativo 800x480)
    "landscape": ((800, 480), 0), "landscape_flipped": ((800, 480), 180),
    "portrait": ((480, 800), 90), "portrait_flipped": ((480, 800), 270),
}

_OLD_SPEED_UNIT = re.compile(r"\{(net_down|net_up|disk_read_kbps|disk_write_kbps)(?::[^{}]*)?\}\s*KB/s")
REMOVED_VARIABLES = {"process_count", "thread_count", "music_level", "music_bass", "music_mid", "music_treble"}
_REMOVED_TEMPLATE = re.compile(r"\{\s*(process_count|thread_count|music_level|music_bass|music_mid|music_treble)(?:\s*[:!][^{}]*)?\s*\}")
_FPS_VARIABLES = {"fps", "frametime", "fps_app"}
_FPS_TEMPLATE = re.compile(r"\{\s*(fps|frametime|fps_app)(?:\s*[:!][^{}]*)?\s*\}")
_FPS_STATIC_LABELS = {"fps", "游戏帧率", "帧时间", "帧时间 ms", "frametime", "frame ms"}
_MEDIA_TEMPLATE = re.compile(r"\{\s*media_")
VISUAL_TRANSITIONS = ("wipe_right", "wipe_left", "wipe_down", "wipe_up", "center", "iris", "diagonal")
TARGET_FPS = 30  # TURZX 五英寸副屏的最佳刷新节拍，不再暴露容易误设的低帧率上限

# 同一屏内，同一种图形只负责一种信息：仪表/读数看当前值，趋势图看历史变化。
_VALUE_VIS_TYPES = ("gauge", "graph", "bar")
_VALUE_VIS_PRIORITY = {"gauge": 0, "graph": 1, "bar": 2}
_DUPLICATE_TREND_TO_TEMP = {"cpu_percent": "cpu_temp", "gpu_percent": "gpu_temp"}
# 只有这些真正的音乐播放器可以触发音乐屏。系统回环中的游戏、视频、提示音不再作为
# “其它音乐”的判定依据；声卡回环只负责绘制音乐律动和控制律动颜色。
MUSIC_PLAYER_NAMES = ("网易云音乐", "QQ 音乐", "酷狗音乐", "酷我音乐", "Spotify", "媒体播放器",
                      "Groove 音乐", "iTunes", "Apple Music", "MusicBee", "foobar2000")


def orientation_mode(value):
    return "portrait" if str(value or "").startswith("portrait") else "landscape"


def _built_in_layout(screen):
    return screen.get("theme_id") in themes.PRESET_THEMES or screen.get("preset_id") in themes.PRESET_REVISIONS


def _generate_portrait(screen, landscape_widgets, skin=None, sample_values=None):
    widgets = portrait_layout.portrait_widgets(landscape_widgets)
    widgets = portrait_layout.fit_text_widgets(widgets, skin, sample_values)
    screen["widgets"] = widgets
    screen["_portrait_layout_version"] = portrait_layout.LAYOUT_VERSION
    return widgets


def adapt_screen_layout(screen, target_mode, skin=None, sample_values=None):
    """把同一屏幕切换到横/竖布局；两套控件分别保存在 _layouts，来回切换不丢编辑。"""
    if screen.get("kind") == "device_video" or not isinstance(screen.get("widgets"), list):
        return False
    current = screen.get("_layout_mode")
    if current is None:
        current = "landscape"  # 旧配置与预设全部以 800×480 横屏设计为原始布局
    if current == target_mode:
        # 1.3.0 自动生成的竖屏预设可能缺少文字收边；升级到当前排版版本。原横屏布局一直保留，可无损重排。
        if target_mode == "portrait" and _built_in_layout(screen) and int(screen.get("_portrait_layout_version", 1)) < portrait_layout.LAYOUT_VERSION:
            landscape = ((screen.get("_layouts") or {}).get("landscape") or {}).get("widgets")
            if isinstance(landscape, list):
                _generate_portrait(screen, landscape, skin, sample_values)
                return True
        return False
    layouts = screen.setdefault("_layouts", {})
    layouts[current] = {"widgets": copy.deepcopy(screen.get("widgets", []))}
    saved = layouts.get(target_mode)
    saved_ok = isinstance(saved, dict) and isinstance(saved.get("widgets"), list)
    if saved_ok and target_mode == "portrait" and _built_in_layout(screen) and int(screen.get("_portrait_layout_version", 1)) < portrait_layout.LAYOUT_VERSION:
        saved_ok = False
    if saved_ok:
        screen["widgets"] = copy.deepcopy(saved["widgets"])
    elif target_mode == "portrait":
        _generate_portrait(screen, screen.get("widgets", []), skin, sample_values)
        screen["_layout_mode"] = target_mode
        return True
    else:
        # 仅影响在竖屏中新建、从未有过横屏布局的自建屏幕：保留控件并居中，避免丢失。
        screen["widgets"] = copy.deepcopy(screen.get("widgets", []))
    screen["_layout_mode"] = target_mode
    return True


def normalize_orientation_layouts(cfg):
    target = orientation_mode(cfg.get("settings", {}).get("orientation"))
    sample_values = editor_preview_values({})
    changed = False
    for screen in cfg.get("screens", []):
        skin = cfg.get("skins", {}).get(screen.get("skin") or cfg.get("settings", {}).get("skin"), {})
        changed = adapt_screen_layout(screen, target, skin, sample_values) or changed
    return changed


def update_screen_backgrounds(cfg):
    """给内置主题的每个屏幕升级独立的动态背景皮肤；版本号防止重复覆盖。"""
    changed = False
    for screen in cfg.get("screens", []):
        owner = screen.get("theme_id")
        if owner not in themes.PRESET_THEMES or int(screen.get("_bg_variant_version", 1)) >= screen_bg.BG_VERSION:
            continue
        role = screen.get("theme_role")
        if not role:
            text = (str(screen.get("preset_id") or "") + " " + str(screen.get("name") or "")).lower()
            role = next((r for k, r in (("music", "music"), ("音乐", "music"), ("game", "game"), ("游戏", "game"), ("weather", "weather"), ("天气", "weather"), ("气象", "weather"), ("network", "network"), ("网络", "network"), ("通讯", "network"), ("hardware", "hardware"), ("硬件", "hardware"), ("整备", "hardware"), ("仪表", "hardware"), ("clock", "clock"), ("时间", "clock")) if k in text), "status")
            screen["theme_role"] = role
        screen_bg.apply_screen_background(screen, owner, role, str(screen.get("preset_id") or screen.get("name") or "screen"))
        changed = True
    return changed


def migrate_skin_names(cfg):
    """内置皮肤统一去掉“风格”后缀；迁移配置键、全局选择、屏幕引用与自定义主题元数据。"""
    rename = themes.SKIN_NAME_MIGRATIONS
    changed = False
    skins = cfg.setdefault("skins", {})
    for old, new in rename.items():
        if old not in skins:
            continue
        if new not in skins:
            skins[new] = skins.pop(old)
        else:
            skins.pop(old)
        changed = True
    def fix(value):
        return rename.get(value, value)
    settings = cfg.setdefault("settings", {})
    new_skin = fix(settings.get("skin"))
    if new_skin != settings.get("skin"):
        settings["skin"] = new_skin
        changed = True
    for screen in cfg.get("screens", []):
        if screen.get("skin") in rename:
            screen["skin"] = fix(screen["skin"])
            changed = True
    for meta in cfg.get("custom_themes", {}).values():
        if meta.get("skin") in rename:
            meta["skin"] = fix(meta["skin"])
            changed = True
    return changed

# 网页编辑器示例的字段与稳定基线。动态数值由 _editor_signals 生成，只在编辑器副本与 editor_values 参考字段中出现。
EDITOR_EXAMPLES = {
    "cpu_percent": 41, "cpu_freq": 5200, "cpu_temp": 68, "cpu_power": 72, "cpu_cores": "8C / 16T",
    "cpu_vendor": "AMD", "cpu_name": "Ryzen 7 9700X", "cpu_name_full": "AMD Ryzen 7 9700X 8-Core Processor",
    "gpu_percent": 38, "gpu_temp": 61, "gpu_power": 118, "gpu_mem_used": 3.8,
    "gpu_mem_total": 12, "gpu_mem_percent": 32, "gpu_fan": 37, "gpu_clock": 2450,
    "gpu_vendor": "NVIDIA", "gpu_name": "RTX 5070", "gpu_name_full": "NVIDIA GeForce RTX 5070",
    "ram_percent": 54, "ram_used": 8.6, "ram_total": 16,
    "fps": 144, "frametime": 6.9, "fps_app": "Counter-Strike 2",
    "disk_percent": 46, "disk_c_percent": 46, "disk_c_used": 188, "disk_c_total": 407, "disk_c_free": 219, "disk_c_label": "系统盘",
    "disk_read_kbps": 0.24, "disk_write_kbps": 1.86,
    "net_down": 1.25, "net_up": 0.18, "ping_ms": 12, "ping_jitter_ms": 0.8, "ping_loss": 0.4,
    "media_title": "海阔天空", "media_artist": "Beyond", "media_album": "乐与怒",
    "media_status": "播放中", "media_app": "网易云音乐", "media_progress": 34.3,
    "media_position": "1:47", "media_duration": "5:12",
    "media_lyric": "让晚风把今天轻轻翻页", "media_lyric_next": "把未做完的梦留给明天", "media_lyric_prev": "",
    "media_lyric_translation": "The evening breeze gently turns today's page", "media_lyric_source": "编辑器示例",
    "weather_city": "成都", "weather_icon": "sun", "weather_temp": 24, "weather_feels": 25, "weather_desc": "晴朗", "weather_hum": 58,
    "weather_wind": 12, "weather_max": 28, "weather_min": 18, "weather_rain": 10,
    "weather_uv": 5, "weather_wind_dir": 126, "weather_sunrise": "06:12", "weather_sunset": "18:45",
    "hostname": "NIKU", "uptime": "1天3小时26分钟",
}

# 每次启动从示例基线的 1:47 / 1天3小时26分钟开始播放；只影响网页编辑演示，不读取系统开机时长。
_EDITOR_T0 = time.monotonic()


def _editor_signals(t):
    """网页示例时间线的连续信号；t 为秒。曲线与实时读数共用同一组函数，右端值与舞台数字一致。"""
    s = math.sin
    cpu = 41.0 + 7.0 * s(t * .90) + 2.2 * s(t * 2.30 + .5)
    gpu = 38.0 + 9.0 * s(t * .73 + 1.2) + 3.0 * s(t * 1.90)
    fps = 144.0 + 6.0 * s(t * 1.35) + 3.0 * s(t * 2.80 + .7)
    ram = 54.0 + 1.2 * s(t * .24) + .4 * s(t * .90 + .8)
    vram = 3.8 + .35 * s(t * .22) + .12 * s(t * .90 + .6)
    return {
        "cpu_percent": cpu, "cpu_freq": 5200.0 + 140.0 * s(t * .55) + 45.0 * s(t * 1.30),
        "cpu_temp": 68.0 + 2.5 * s(t * .38 + .4) + .6 * s(t * 1.40),
        "cpu_power": 72.0 + 8.0 * s(t * .60) + 3.0 * s(t * 1.70),
        "gpu_percent": gpu, "gpu_temp": 61.0 + 2.8 * s(t * .32 + .8) + .7 * s(t * 1.10),
        "gpu_power": 118.0 + 14.0 * s(t * .67 + .4) + 5.0 * s(t * 1.80),
        "gpu_mem_used": vram, "gpu_mem_percent": vram / 12.0 * 100.0,
        "gpu_fan": 37.0 + 5.0 * s(t * .40 + .3) + 2.0 * s(t * 1.10),
        "gpu_clock": 2450.0 + 70.0 * s(t * .80) + 25.0 * s(t * 1.90 + .2),
        "ram_percent": ram, "ram_used": ram * 16.0 / 100.0, "ram_total": 16.0,
        "fps": fps, "frametime": 1000.0 / fps,
        "disk_read_kbps": max(.02, .24 + .17 * s(t * .90) + .06 * s(t * 2.10 + .3)),
        "disk_write_kbps": max(.08, 1.86 + .55 * s(t * .62 + .5) + .25 * s(t * 1.50)),
        "net_down": max(.08, 1.25 + .62 * s(t * .70) + .22 * s(t * 1.90 + .6)),
        "net_up": max(.02, .18 + .09 * s(t * .84 + 1.0) + .04 * s(t * 2.20)),
        "ping_ms": max(2.0, 12.0 + 1.8 * s(t * .65) + .8 * s(t * 1.70 + .4)),
        "ping_jitter_ms": max(.1, .8 + .25 * s(t * 1.10 + .3) + .10 * s(t * 2.50)),
        "ping_loss": max(0.0, .4 + .22 * s(t * .55 + .6) + .08 * s(t * 1.80)),
    }


def _editor_clock(seconds):
    seconds = max(0, int(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def _editor_uptime(seconds):
    seconds = max(0, int(seconds))
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    return "".join(f"{value}{unit}" for value, unit in ((days, "天"), (hours, "小时"), (minutes, "分钟"), (secs, "秒")) if value) or "0秒"


def editor_preview_values(real_values, now=None):
    """网页编辑舞台的动态示例：全部变量由独立示例时间线生成，只覆盖返回副本，不影响真实传感器或实体屏。"""
    t = (time.monotonic() - _EDITOR_T0) if now is None else float(now)
    values = dict(real_values)
    values.update(EDITOR_EXAMPLES)  # 字符串、天气等稳定示例；数值读数在下面按示例时间线持续变化。
    raw = _editor_signals(t)
    values.update({
        "cpu_percent": round(raw["cpu_percent"], 1), "cpu_freq": int(round(raw["cpu_freq"])),
        "cpu_temp": int(round(raw["cpu_temp"])), "cpu_power": int(round(raw["cpu_power"])),
        "gpu_percent": round(raw["gpu_percent"], 1), "gpu_temp": round(raw["gpu_temp"], 1),
        "gpu_power": int(round(raw["gpu_power"])), "gpu_mem_used": round(raw["gpu_mem_used"], 1),
        "gpu_mem_percent": int(round(raw["gpu_mem_percent"])), "gpu_fan": round(raw["gpu_fan"], 1),
        "gpu_clock": int(round(raw["gpu_clock"])), "ram_percent": round(raw["ram_percent"], 1),
        "ram_used": round(raw["ram_used"], 1), "ram_total": 16, "fps": int(round(raw["fps"])),
        "frametime": round(raw["frametime"], 1), "disk_read_kbps": round(raw["disk_read_kbps"], 2),
        "disk_write_kbps": round(raw["disk_write_kbps"], 2), "net_down": round(raw["net_down"], 2),
        "net_up": round(raw["net_up"], 2), "ping_ms": int(round(raw["ping_ms"])),
        "ping_jitter_ms": round(raw["ping_jitter_ms"], 1), "ping_loss": round(raw["ping_loss"], 1),
    })
    # 示例歌曲 5:12，从 1:47 开始向前播放，到结尾后从头循环。
    duration = 312
    position = (107 + int(t)) % duration
    values.update(media_duration="5:12", media_position=_editor_clock(position),
                  media_progress=round(position / duration * 100.0, 1), uptime=_editor_uptime(98760 + int(t)))
    # 歌词示例与播放进度同步循环；这只是编辑器演示，实体屏只显示网易云真实 LRC。
    demo_lyrics = ("让晚风把今天轻轻翻页", "把未做完的梦留给明天", "星光沿着窗台慢慢落下来",
                   "这一刻的旋律刚好遇见你", "等下一段副歌我们再一起唱", "夜色会把所有疲惫轻轻收藏")
    lyric_index = int(t // 4) % len(demo_lyrics)
    values.update(media_lyric=demo_lyrics[lyric_index],
                  media_lyric_prev=demo_lyrics[(lyric_index - 1) % len(demo_lyrics)],
                  media_lyric_next=demo_lyrics[(lyric_index + 1) % len(demo_lyrics)],
                  media_lyric_translation="The evening breeze gently turns today's page", media_lyric_source="编辑器示例",
                  _lyric_context=tuple((offset, demo_lyrics[(lyric_index + offset) % len(demo_lyrics)],
                                        "The evening breeze gently turns today's page" if offset == 0 else "")
                                       for offset in (-1, 0, 1, 2, 3, 4)),
                  _lyric_progress=(t % 4.0) / 4.0, _lyric_char_progress=(), _lyric_char_times=(),
                  _lyric_line_window=(0.0, 0.0),
                  _media_sampled_at=time.monotonic(), _album_artwork="")
    # 彩色音乐点阵：32 个频段按不同相位起伏，波峰跟随衰减，编辑舞台无需系统声音也会持续律动。
    phase = t * 2.25
    bands = tuple(max(.04, min(1.0, .47 + .29 * math.sin(i * .265 + phase) + .15 * math.sin(i * .605 - phase * .72) + .08 * math.sin(i * .095 + phase * .31))) for i in range(64))
    peaks = tuple(min(1.0, max(value, .28 + .20 * math.sin(i * .185 - phase * .40) + .10 * math.sin(i * .415 + phase * .21))) for i, value in enumerate(bands))
    values.update(music_bands=bands, music_peaks=peaks, music_active=True,
                  music_level=round(62.0 + 14.0 * math.sin(t * 1.8), 1), music_bass=round(72.0 + 16.0 * math.sin(t * 1.25 + .6), 1),
                  music_mid=round(48.0 + 13.0 * math.sin(t * 1.65 + 1.4), 1), music_treble=round(35.0 + 11.0 * math.sin(t * 2.40 + .2), 1))
    return values


def editor_preview_history(real_history, now=None):
    """网页编辑舞台的动态参考走势：每次绘制都向前滚动，右端与当前示例数字一致。"""
    t = (time.monotonic() - _EDITOR_T0) if now is None else float(now)
    keys = tuple(_editor_signals(0))
    out = {}
    for key in keys:
        length = len(real_history.get(key) or ()) or 120
        step = .14
        out[key] = [_editor_signals(t - (length - 1 - i) * step)[key] for i in range(length)]
    return out


def remove_obsolete_widgets(cfg):
    """直接删除引用已下线变量的控件，不再向用户提供这些变量。"""
    changed = False
    for screen in cfg.get("screens", []):
        widgets = screen.get("widgets", [])
        kept = []
        for widget in widgets:
            obsolete = widget.get("value") in REMOVED_VARIABLES
            if not obsolete:
                obsolete = any(_REMOVED_TEMPLATE.search(str(widget.get(key, ""))) for key in ("text", "label", "placeholder"))
            if obsolete:
                changed = True
            else:
                kept.append(widget)
        if len(kept) != len(widgets):
            screen["widgets"] = kept
    return changed


def remember_theme_deletions(old_cfg, cfg):
    """只记住某一套主题内被删除的屏幕，绝不跨主题同步删除。"""
    if not old_cfg:
        return False
    new_ids = {s.get("preset_id") for s in cfg.get("screens", []) if s.get("preset_id")}
    deleted = cfg.setdefault("settings", {}).setdefault("theme_deleted", {})
    changed = False
    for screen in old_cfg.get("screens", []):
        owner, pid = screen.get("theme_id"), screen.get("preset_id")
        if owner in themes.PRESET_THEMES and pid and pid not in new_ids:
            ids = deleted.setdefault(owner, [])
            if pid not in ids:
                ids.append(pid)
                changed = True
    return changed


def migrate_speed_units(cfg):
    """旧屏幕里的 KB/s 字面量随变量一起升级为两位小数的 MB/s。"""
    changed = False
    for screen in cfg.get("screens", []):
        for widget in screen.get("widgets", []):
            for key in ("text", "label", "placeholder"):
                value = widget.get(key)
                if isinstance(value, str) and "KB/s" in value:
                    updated = _OLD_SPEED_UNIT.sub(lambda m: "{" + m.group(1) + ":.2f} MB/s", value)
                    if updated != value:
                        widget[key] = updated
                        changed = True
    return changed


def update_builtin_presets(cfg):
    """就地升级现有内置预设，让老用户也获得更多走势图；不新增屏幕、不碰自定义主题。"""
    revisions = themes.PRESET_REVISIONS
    names = {themes.LAYOUTS[key][0]: key for key in revisions}
    theme_fresh = {}
    for owner in themes.PRESET_THEMES:
        for fresh in preset_designs.build_theme(owner):
            pid = fresh.get("preset_id", "")
            theme_fresh[(owner, pid)] = fresh
    jobs = []
    renamed = False
    for screen in cfg.get("screens", []):
        key = screen.get("preset_id") or names.get(screen.get("name"))
        # 主题专属屏幕（含苹果直接复用的完整面板/游戏/音乐）必须用该主题的构建结果升级，
        # 这样主题归属和每屏独立动态背景都会保留；legacy 旧预设才回退到通用布局。
        fresh = theme_fresh.get((screen.get("theme_id"), key))
        if fresh is not None:
            if screen.get("name") != fresh.get("name"):
                screen["name"] = fresh.get("name")
                renamed = True
            if int(screen.get("preset_version", 0)) < int(fresh.get("preset_version", 0)):
                jobs.append((screen, copy.deepcopy(fresh)))
            continue
        target = revisions.get(key)
        if target is not None:
            if int(screen.get("preset_version", 0)) < target:
                jobs.append((screen, themes.LAYOUTS[key][2]()))
    if not jobs:
        return renamed
    # 原地更新前保留一份可回退配置；只写一次，不覆盖更早的备份。
    backup = os.path.join(os.path.dirname(CONFIG_PATH), "backups", "before-existing-trends-v2.json")
    if not os.path.exists(backup):
        os.makedirs(os.path.dirname(backup), exist_ok=True)
        with open(backup, "w", encoding="utf8") as f:
            json.dump(cfg, f, ensure_ascii=False, separators=(",", ":"))
    for screen, fresh in jobs:
        # 自动显示开关属于用户选择，预设版式升级时保留；新预设没有该字段时仍使用新默认值。
        for keep in ("enabled", "duration", "skin", "theme_id", "auto_on_music", "auto_on_game"):
            if keep in screen:
                fresh[keep] = screen[keep]
        screen.clear()
        screen.update(fresh)
    return True


def is_music_screen(screen):
    """识别音乐播放页（含旧版自定义主题克隆后丢失 theme_role 的副本）。"""
    role = screen.get("theme_role")
    if role:
        return role == "music"
    preset = str(screen.get("preset_id") or "").lower()
    if preset in ("music_stage", "music_full") or any(k in preset for k in ("music", "audio", "media")):
        return True
    return any(isinstance(w, dict) and w.get("type") in ("lyric", "album") for w in screen.get("widgets", ()))


def normalize_music_auto_screens(cfg):
    """音乐屏默认只由播放场景触发；已明确关掉该开关的用户选择保持不变。"""
    changed = False
    for screen in cfg.get("screens", []):
        if is_music_screen(screen) and "auto_on_music" not in screen:
            screen["auto_on_music"] = True
            changed = True
    return changed


def migrate_lyric_widgets(cfg):
    """2.11.1：三行歌词固定、移除废弃隐藏项，并把歌词翻译的新默认值设为开启。"""
    settings = cfg.setdefault("settings", {})
    revision = int(settings.get("lyrics_translation_rev", 0))
    if revision >= 2:
        return False
    for screen in cfg.get("screens", []):
        for widget in screen.get("widgets", []):
            if isinstance(widget, dict) and widget.get("type") == "lyric":
                if revision < 1:
                    widget["show_translation"] = True
                widget.pop("show_next", None)
                widget.pop("backdrop", None)
                widget.pop("hidden", None)
    settings["lyrics_translation_rev"] = 2
    return True


def normalize_runtime_fps(cfg):
    """移除旧版可调帧率上限；引擎固定使用最佳 30 fps。"""
    return cfg.setdefault("settings", {}).pop("max_fps", None) is not None


def migrate_auto_triggers(cfg):
    """2.11.1：首次升级把音乐、游戏自动触发统一设为默认开启，之后保留用户选择。"""
    settings = cfg.setdefault("settings", {})
    if int(settings.get("auto_triggers_rev", 0)) >= 1:
        return False
    settings["scene_auto_enabled"] = True
    settings["netease_auto_enabled"] = True
    settings["auto_triggers_rev"] = 1
    return True


def migrate_game_temperature_graphs(cfg):
    """游戏触发屏的 CPU/GPU 占用曲线改为温度趋势；高达、EVA 保留原设计。"""
    settings = cfg.setdefault("settings", {})
    previous = int(settings.get("game_temp_graph_rev", 0))
    if previous >= 5:
        return False
    conversions = {"cpu_percent": ("cpu_temp", "cpu_temp", "$accent"),
                   "gpu_percent": ("gpu_temp", "gpu_temp", "$accent2")}
    for screen in cfg.get("screens", []):
        if screen.get("preset_id") in ("theme_gundam_battle", "theme_eva_sync"):
            continue
        if not (screen.get("auto_on_game") or screen.get("theme_role") == "game"):
            continue
        widgets = screen.get("widgets", [])
        needed = {}
        for widget in widgets:
            if not isinstance(widget, dict) or widget.get("type") != "graph":
                continue
            target = conversions.get(widget.get("value"))
            if not target:
                continue
            value, token, default_color = target
            widget.update(value=value, min=25, max=100)
            needed[token] = (widget, default_color)
        for token, (graph, default_color) in needed.items():
            has_label = any(isinstance(w, dict) and w.get("type") == "text" and
                            "{" + token in str(w.get("text", "")) for w in widgets)
            if not has_label:
                widgets.append({"type": "text", "text": "温度 {" + token + "}℃",
                                "x": graph.get("x", 0), "y": max(0, int(graph.get("y", 40)) - 36),
                                "w": graph.get("w", 148), "h": 30, "size": 22,
                                "color": graph.get("color") or default_color,
                                "font": "$font_num", "align": "center"})
    # v4：温度读数紧贴走势图上方，频率/功耗/显存移到图下方；GPU 与 CPU 对称。
    for screen in cfg.get("screens", []):
        if screen.get("preset_id") in ("theme_gundam_battle", "theme_eva_sync"):
            continue
        widgets = screen.get("widgets", [])
        compact_eve = screen.get("preset_id") == "theme_eve_warp"
        for widget in widgets:
            if not isinstance(widget, dict) or widget.get("type") != "graph" or widget.get("value") not in ("cpu_temp", "gpu_temp"):
                continue
            if compact_eve:
                widget.update(y=252, h=48, fill=True)
            else:
                widget.update(y=194, h=72, fill=True)
        for widget in widgets:
            if not isinstance(widget, dict) or widget.get("type") != "text":
                continue
            text = str(widget.get("text", ""))
            if "{cpu_temp" in text or "{gpu_temp" in text:
                widget["y"] = 206 if compact_eve else 140
                widget["h"] = 38 if compact_eve else 46
            elif compact_eve and ("{cpu_power" in text or "{gpu_power" in text):
                widget["y"] = 312
            elif not compact_eve and "{cpu_freq" in text:
                widget.update(y=286, h=28)
            elif not compact_eve and "{gpu_mem_used" in text:
                widget.update(y=286, h=28)
    # v5：“处理器/显卡”和纯 CPU/GPU 标题替换为动态厂商标识 + 型号。
    label_re = re.compile(r"\s*[\[【]?\s*(CPU|GPU|处理器|显卡)\s*[\]】]?\s*", re.IGNORECASE)
    for screen in cfg.get("screens", []):
        if screen.get("preset_id") in ("theme_gundam_battle", "theme_eva_sync"):
            continue
        if not (screen.get("auto_on_game") or screen.get("theme_role") == "game"):
            continue
        widgets = screen.get("widgets", [])
        devices = {w.get("device") for w in widgets if isinstance(w, dict) and w.get("type") == "brand"}
        for index, widget in enumerate(list(widgets)):
            if not isinstance(widget, dict) or widget.get("type") != "text":
                continue
            match = label_re.fullmatch(str(widget.get("text", "")))
            if not match:
                continue
            device = "cpu" if match.group(1).upper() in ("CPU", "处理器") else "gpu"
            if device in devices:
                continue
            widgets[index] = {"type": "brand", "device": device,
                              "x": widget.get("x", 28 if device == "cpu" else 624),
                              "y": widget.get("y", 28),
                              "w": widget.get("w", 148), "h": widget.get("h", 28),
                              "color": "$text", "font": widget.get("font") or "$font_num", "style": "badge"}
            devices.add(device)
    # v2 曾把高达/EVA 也改成温度面板；这两套明确保持原机甲装饰与同步仪表盘。
    if previous == 2:
        for theme_id, preset_id in (("gundam", "theme_gundam_battle"), ("eva", "theme_eva_sync")):
            fresh = next((s for s in preset_designs.build_theme(theme_id) if s.get("preset_id") == preset_id), None)
            if not fresh:
                continue
            for screen in cfg.get("screens", []):
                if screen.get("preset_id") == preset_id:
                    screen["widgets"] = copy.deepcopy(fresh["widgets"])
                    screen["_portrait_layout_version"] = 0
                    for key in ("portrait", "portrait_flipped"):
                        (screen.get("_layouts") or {}).pop(key, None)
    settings["game_temp_graph_rev"] = 5
    return True


def _expand_trend_into_released_bar(graph, bar):
    """进度条与走势图上下叠放时，让保留的走势图接管两行合并后的空间。"""
    if bar.get("vertical"):
        return False
    try:
        gx, gy, gw, gh = (float(graph.get(k, 0)) for k in ("x", "y", "w", "h"))
        bx, by, bw, bh = (float(bar.get(k, 0)) for k in ("x", "y", "w", "h"))
    except (TypeError, ValueError):
        return False
    # 仅处理同一列、相邻的两条控件；不移动独立摆放或不同宽度的进度条。
    if abs(gx - bx) > 4 or abs(gw - bw) > 4:
        return False
    gap = max(by - (gy + gh), gy - (by + bh))
    if gap > 8:
        return False
    left, top = min(gx, bx), min(gy, by)
    right, bottom = max(gx + gw, bx + bw), max(gy + gh, by + bh)
    geometry = {"x": int(round(left)), "y": int(round(top)),
                "w": max(1, int(round(right - left))), "h": max(1, int(round(bottom - top)))}
    if all(graph.get(k) == value for k, value in geometry.items()):
        return False
    graph.update(geometry)
    return True


def normalize_value_visuals(widgets):
    """同屏同值只保留一种当前值图形，并把重复曲线升级为互补的温度趋势。

    仪表盘比进度条承载更多信息，因此 CPU/GPU 仪表盘保留实时占用率；原本重复的
    占用率曲线改为同硬件的温度历史。若已经有温度曲线，则直接移除重复项。
    只有进度条与走势图时保留走势图，并把被移除进度条让出的空间交给走势图。
    """
    if not isinstance(widgets, list):
        return False
    changed = False
    remove = set()
    reclaimed = []

    for source, target in _DUPLICATE_TREND_TO_TEMP.items():
        gauges = [w for w in widgets if isinstance(w, dict) and w.get("type") == "gauge" and w.get("value") == source]
        graphs = [w for w in widgets if isinstance(w, dict) and w.get("type") == "graph" and w.get("value") == source]
        if not gauges or not graphs:
            continue
        target_exists = any(isinstance(w, dict) and w.get("type") == "graph" and w.get("value") == target for w in widgets)
        for graph in graphs:
            if target_exists:
                remove.add(id(graph))
                changed = True
                continue
            graph.update(value=target, min=25, max=100, fill=True)
            target_exists = True
            changed = True

    by_value = {}
    for widget in widgets:
        if not isinstance(widget, dict) or id(widget) in remove:
            continue
        if widget.get("type") in _VALUE_VIS_TYPES and widget.get("value"):
            by_value.setdefault(widget["value"], []).append(widget)
    for group in by_value.values():
        if len(group) < 2:
            continue
        # 同优先级保留原顺序中的第一个；其余控件释放给更有信息量的图形。
        winner = min(group, key=lambda w: _VALUE_VIS_PRIORITY.get(w.get("type"), 9))
        for loser in group:
            if loser is winner:
                continue
            remove.add(id(loser))
            changed = True
            if winner.get("type") == "graph" and loser.get("type") == "bar":
                reclaimed.append((winner, loser))

    for graph, bar in reclaimed:
        if id(graph) not in remove:
            changed = _expand_trend_into_released_bar(graph, bar) or changed
    if remove:
        widgets[:] = [w for w in widgets if id(w) not in remove]
    return changed


def migrate_value_visualizations(cfg):
    """2.12：所有已有屏幕统一去重，包括横竖屏缓存与用户复制到自定义主题的屏幕。"""
    settings = cfg.setdefault("settings", {})
    if int(settings.get("value_viz_rev", 0)) >= 1:
        return False
    for screen in cfg.get("screens", []):
        if not isinstance(screen, dict):
            continue
        normalize_value_visuals(screen.get("widgets"))
        layouts = screen.get("_layouts")
        if isinstance(layouts, dict):
            for layout in layouts.values():
                if isinstance(layout, dict):
                    normalize_value_visuals(layout.get("widgets"))
    settings["value_viz_rev"] = 1
    return True


def _widget_rect(widget):
    try:
        return tuple(float(widget.get(k, 0)) for k in ("x", "y", "w", "h"))
    except (AttributeError, TypeError, ValueError):
        return None


def _center_inside(widget, rect):
    bounds = _widget_rect(widget)
    if not bounds or not rect:
        return False
    x, y, w, h = bounds
    px, py, pw, ph = rect
    cx, cy = x + w / 2, y + h / 2
    return px <= cx <= px + pw and py <= cy <= py + ph


def _is_fps_widget(widget):
    if not isinstance(widget, dict):
        return False
    if widget.get("type") in ("graph", "bar", "gauge") and widget.get("value") in _FPS_VARIABLES:
        return True
    if any(_FPS_TEMPLATE.search(str(widget.get(k, ""))) for k in ("text", "label", "placeholder")):
        return True
    if widget.get("type") == "text":
        compact = " ".join(str(widget.get("text", "")).strip().lower().split())
        return compact in _FPS_STATIC_LABELS
    return False


def _strip_fps_widgets(widgets):
    """移除非游戏屏的 FPS 读数、静态伴随标签及只承载它们的空白面板。"""
    if not isinstance(widgets, list):
        return False, []
    removed = [w for w in widgets if _is_fps_widget(w)]
    if not removed:
        return False, []
    remove_ids = {id(w) for w in removed}
    freed_panels = []
    for panel in widgets:
        if not isinstance(panel, dict) or panel.get("type") != "panel":
            continue
        rect = _widget_rect(panel)
        inner_removed = [w for w in removed if w is not panel and w.get("type") != "panel" and _center_inside(w, rect)]
        if len(inner_removed) < 2:
            continue
        remaining = [w for w in widgets if id(w) not in remove_ids and w is not panel and
                     isinstance(w, dict) and w.get("type") not in ("panel", "deco", "vector") and _center_inside(w, rect)]
        if remaining:
            continue
        remove_ids.add(id(panel))
        freed_panels.append(rect)
    widgets[:] = [w for w in widgets if id(w) not in remove_ids]
    return True, freed_panels


def _reflow_dashboard_without_fps(widgets, freed_panels):
    """旧版完整面板移除 FPS 后，让 RAM/磁盘接管底部区域，横竖屏分别重排。"""
    ram_bar = next((w for w in widgets if isinstance(w, dict) and w.get("type") == "bar" and w.get("value") == "ram_percent"), None)
    if ram_bar is None:
        return False
    panels = [w for w in widgets if isinstance(w, dict) and w.get("type") == "panel" and w is not ram_bar]
    ram_panel = next((p for p in sorted(panels, key=lambda w: float(w.get("w", 0)) * float(w.get("h", 0)))
                      if _center_inside(ram_bar, _widget_rect(p))), None)
    if ram_panel is None:
        return False
    old = _widget_rect(ram_panel)
    changed = False
    for freed in freed_panels:
        fx, fy, fw, fh = freed
        rx, ry, rw, rh = old
        children = [w for w in widgets if isinstance(w, dict) and w is not ram_panel and _center_inside(w, old)]
        # 横屏：FPS 与 RAM 两块并排，RAM 扩展为整行。
        if abs(fy - ry) <= 6 and abs((fy + fh) - (ry + rh)) <= 6 and fx + fw <= rx + 12:
            right = rx + rw
            ram_panel.update(x=int(fx), w=int(right - fx))
            for child in children:
                raw = str(child.get("text", ""))
                if child is ram_bar:
                    child.update(x=int(fx + 24), y=348, w=int(right - fx - 48), h=10)
                elif child.get("type") == "drives":
                    child.update(x=int(fx + 24), y=368, w=int(right - fx - 48), h=92)
                elif "ram_used" in raw:
                    child.update(x=int(fx + 24), y=318, w=430, h=26)
                elif "ram_percent" in raw:
                    child.update(x=int(right - 172), y=318, w=148, h=26)
                else:
                    continue
                changed = True
            continue
        # 竖屏：FPS 卡片位于 RAM 卡片正上方，把两张卡片的高度合并给 RAM。
        if (fy + fh <= ry + 12 and abs((fx + fw / 2) - (rx + rw / 2)) <= 30
                and abs(fw - rw) <= 120):
            bottom = ry + rh
            ram_panel.update(y=int(fy), h=int(bottom - fy))
            for child in children:
                raw = str(child.get("text", ""))
                if child is ram_bar:
                    child.update(x=int(fx + 14), y=int(fy + 60), w=int(fw - 28), h=10)
                elif child.get("type") == "drives":
                    child.update(x=int(fx + 14), y=int(fy + 84), w=int(fw - 28), h=max(120, int(bottom - fy - 104)))
                elif "ram_used" in raw:
                    child.update(x=int(fx + 14), y=int(fy + 16), w=int(fw * 0.60), h=32)
                elif "ram_percent" in raw:
                    child.update(x=int(fx + fw * 0.67), y=int(fy + 16), w=int(fw * 0.30), h=32)
                else:
                    continue
                changed = True
    return changed


def migrate_fps_game_only(cfg):
    """FPS 只属于游戏触发屏；其他屏幕移除读数并重新填满释放的空间。"""
    settings = cfg.setdefault("settings", {})
    if int(settings.get("fps_game_only_rev", 0)) >= 1:
        return False
    for screen in cfg.get("screens", []):
        if not isinstance(screen, dict) or screen.get("auto_on_game") or screen.get("theme_role") == "game":
            continue
        targets = [screen.get("widgets")]
        layouts = screen.get("_layouts")
        if isinstance(layouts, dict):
            targets.extend(layout.get("widgets") for layout in layouts.values() if isinstance(layout, dict))
        for widgets in targets:
            changed, freed = _strip_fps_widgets(widgets)
            if changed and freed:
                _reflow_dashboard_without_fps(widgets, freed)
    settings["fps_game_only_rev"] = 1
    return True


def _is_media_playback_widget(widget):
    if not isinstance(widget, dict):
        return False
    if widget.get("type") in ("lyric", "album", "music"):
        return True
    if widget.get("type") in ("graph", "bar", "gauge") and str(widget.get("value", "")).startswith("media_"):
        return True
    return any(_MEDIA_TEMPLATE.search(str(widget.get(k, ""))) for k in ("text", "label", "placeholder", "show_if"))


def migrate_media_music_only(cfg):
    """播放状态、曲目资料、歌词、封面与律动只属于音乐触发屏。"""
    settings = cfg.setdefault("settings", {})
    if int(settings.get("media_music_only_rev", 0)) >= 1:
        return False
    for screen in cfg.get("screens", []):
        if not isinstance(screen, dict) or screen.get("auto_on_music") or screen.get("theme_role") == "music":
            continue
        targets = [screen.get("widgets")]
        layouts = screen.get("_layouts")
        if isinstance(layouts, dict):
            targets.extend(layout.get("widgets") for layout in layouts.values() if isinstance(layout, dict))
        for widgets in targets:
            if not isinstance(widgets, list):
                continue
            keep = [w for w in widgets if not _is_media_playback_widget(w)]
            if len(keep) == len(widgets):
                continue
            for widget in keep:
                if isinstance(widget, dict) and widget.get("type") == "text" and widget.get("text") == "系统与媒体":
                    widget["text"] = "系统与磁盘"
            widgets[:] = keep
    settings["media_music_only_rev"] = 1
    return True


def refresh_instrument_designs(cfg):
    """2.12：整体重设计所有内置主题，并同时生成新的横屏与竖屏仪表布局。

    只替换仍属于 18 套预设的屏幕；自定义主题和用户自建屏幕不被覆盖。启用状态、
    轮播时长与音乐/游戏触发选择保留。竖屏由同一份新横屏结构重排，不使用旧缓存。
    """
    settings = cfg.setdefault("settings", {})
    if int(settings.get("instrument_refresh_rev", 0)) >= 1:
        return False
    target = orientation_mode(settings.get("orientation"))
    sample = editor_preview_values({})
    sample.update(time="23:58", time_s="23:58:59", date="28/12/2026", weekday="星期三",
                  hostname="DESKTOP-TURZX", uptime="999天23小时59分钟")
    fresh_by_owner = {}
    for owner in themes.PRESET_THEMES:
        fresh_by_owner[owner] = {s.get("preset_id"): s for s in preset_designs.build_theme(owner)}
    if any(isinstance(s, dict) and s.get("preset_id") in fresh_by_owner.get(s.get("theme_id"), {})
           for s in cfg.get("screens", [])):
        backup = os.path.join(os.path.dirname(CONFIG_PATH), "backups", "before-instrument-redesign-2.12.json")
        if not os.path.exists(backup):
            os.makedirs(os.path.dirname(backup), exist_ok=True)
            with open(backup, "w", encoding="utf8") as f:
                json.dump(cfg, f, ensure_ascii=False, separators=(",", ":"))
    for screen in cfg.get("screens", []):
        if not isinstance(screen, dict):
            continue
        owner = screen.get("theme_id")
        fresh = fresh_by_owner.get(owner, {}).get(screen.get("preset_id"))
        if fresh is None:
            continue
        fresh = copy.deepcopy(fresh)
        for keep in ("enabled", "duration", "auto_on_music", "auto_on_game"):
            if keep in screen:
                fresh[keep] = copy.deepcopy(screen[keep])
        if screen.get("skin"):
            fresh["skin"] = screen["skin"]
        landscape = copy.deepcopy(fresh["widgets"])
        skin = cfg.get("skins", {}).get(fresh.get("skin"), {})
        portrait = portrait_layout.fit_text_widgets(portrait_layout.portrait_widgets(landscape), skin, sample)
        fresh["_layouts"] = {"landscape": {"widgets": landscape}, "portrait": {"widgets": portrait}}
        fresh["_layout_mode"] = target
        fresh["_portrait_layout_version"] = portrait_layout.LAYOUT_VERSION
        fresh["widgets"] = copy.deepcopy(portrait if target == "portrait" else landscape)
        screen.clear()
        screen.update(fresh)
    settings["instrument_refresh_rev"] = 1
    return True


def migrate_slow_wide_graphs(cfg):
    """细分 2.12.2：仅按长度决定。恢复紧凑曲线，真正过长的走势图统一改进度条。"""
    settings = cfg.setdefault("settings", {})
    if int(settings.get("slow_wide_progress_rev", 0)) >= 2:
        return False
    sample = editor_preview_values({})
    sample.update(time="23:58", time_s="23:58:59", date="28/12/2026", weekday="星期三",
                  hostname="DESKTOP-TURZX", uptime="999天23小时59分钟")
    canonical = {}
    for screen in cfg.get("screens", []):
        if not isinstance(screen, dict):
            continue
        owner, pid = screen.get("theme_id"), screen.get("preset_id")
        skin_name = screen.get("skin")
        canonical_layouts = {}
        if owner in themes.PRESET_THEMES:
            key = (owner, pid, skin_name)
            if key not in canonical:
                fresh = next((s for s in preset_designs.build_theme(owner) if s.get("preset_id") == pid), None)
                if fresh is not None:
                    skin = cfg.get("skins", {}).get(skin_name, {})
                    canonical[key] = {
                        "landscape": fresh.get("widgets", []),
                        "portrait": portrait_layout.fit_text_widgets(
                            portrait_layout.portrait_widgets(fresh.get("widgets", [])), skin, sample),
                    }
            canonical_layouts = canonical.get(key, {})
        main_mode = "portrait" if str(screen.get("_layout_mode") or "").startswith("portrait") else "landscape"
        targets = [(main_mode, screen.get("widgets"))]
        layouts = screen.get("_layouts")
        if isinstance(layouts, dict):
            targets.extend((mode, layout.get("widgets")) for mode, layout in layouts.items() if isinstance(layout, dict))
        for mode, widgets in targets:
            if not isinstance(widgets, list):
                continue
            expected = canonical_layouts.get(mode, [])
            for index, widget in enumerate(list(widgets)):
                if not instrument_design.is_converted_progress(widget):
                    continue
                replacement = None
                if index < len(expected):
                    candidate = expected[index]
                    if (isinstance(candidate, dict) and candidate.get("type") == "graph"
                            and candidate.get("value") == widget.get("value")):
                        replacement = copy.deepcopy(candidate)
                if replacement is None:
                    restored = instrument_design.restore_graph_from_progress(widget)
                    if restored is not None and not instrument_design.should_use_progress(restored):
                        replacement = restored
                if replacement is not None:
                    widgets[index] = replacement
            instrument_design.normalize_slow_wide_graphs(widgets)
    settings["slow_wide_progress_rev"] = 2
    return True


def upgrade_overlapping_builtin_layouts(cfg):
    """像素级检测真实文字重叠；旧内置布局发生遮挡时升级为该主题的新版布局。"""
    settings = cfg.setdefault("settings", {})
    if int(settings.get("text_overlap_rev", 0)) >= 1:
        return False
    values = editor_preview_values({})
    # editor_preview_values 专注媒体/传感器示例，不包含实时时钟字段；布局审计要补齐
    # 这些变量，否则旧版大时钟与温度文字的交叠会被误判为“模板不可用”。
    values.update(time="23:58", time_s="23:58:59", date="28/12/2026", weekday="星期三",
                  hostname="DESKTOP-TURZX", uptime="999天23小时59分钟")
    fresh_themes = {}
    for screen in cfg.get("screens", []):
        owner = screen.get("theme_id")
        if owner not in themes.PRESET_THEMES:
            continue
        skin_name = screen.get("skin") or cfg.get("settings", {}).get("skin")
        skin = cfg.get("skins", {}).get(skin_name)
        if not isinstance(skin, dict):
            continue
        portrait = str(screen.get("_layout_mode") or "").startswith("portrait")
        collisions = layout_audit.text_collisions(screen, skin, values, (480, 800) if portrait else (800, 480))
        if not collisions:
            continue
        if owner not in fresh_themes:
            fresh_themes[owner] = {s.get("preset_id"): s for s in preset_designs.build_theme(owner)}
        fresh = fresh_themes[owner].get(screen.get("preset_id"))
        if not fresh:
            continue
        screen["widgets"] = copy.deepcopy(fresh.get("widgets", []))
        if portrait:
            screen["_portrait_layout_version"] = 0
            screen.setdefault("_layouts", {})["landscape"] = {"widgets": copy.deepcopy(fresh.get("widgets", []))}
            for key in ("portrait", "portrait_flipped"):
                (screen.get("_layouts") or {}).pop(key, None)
    settings["text_overlap_rev"] = 1
    return True


def add_theme_music_screens(cfg):
    """落日与高达补齐专属音乐屏；其他主题已存在，不恢复用户删除过的屏幕。"""
    settings = cfg.setdefault("settings", {})
    if int(settings.get("music_scene_rev", 0)) >= 1:
        return False
    existing = {s.get("preset_id") for s in cfg.get("screens", [])}
    deleted = settings.setdefault("theme_deleted", {})
    active = settings.get("active_theme_id")
    added = False
    for owner in themes.PRESET_THEMES:
        for screen in preset_designs.build_theme(owner):
            pid = screen.get("preset_id")
            if screen.get("theme_role") != "music" or pid in existing or pid in set(deleted.get(owner, [])):
                continue
            screen["enabled"] = owner == active
            cfg["screens"].append(screen)
            existing.add(pid)
            added = True
    settings["music_scene_rev"] = 1
    return added or True


def add_missing_trigger_screens(cfg):
    """为旧配置补齐缺失的游戏/音乐触发屏；尊重主题删除记录。"""
    settings = cfg.setdefault("settings", {})
    if int(settings.get("trigger_scene_screens_rev", 0)) >= 1:
        return False
    existing = {s.get("preset_id") for s in cfg.get("screens", []) if s.get("preset_id")}
    deleted = settings.setdefault("theme_deleted", {})
    active = active_theme_id(cfg)
    for owner in themes.PRESET_THEMES:
        for screen in preset_designs.build_theme(owner):
            pid = screen.get("preset_id")
            trigger = bool(screen.get("auto_on_game") or screen.get("auto_on_music"))
            if not trigger or pid in existing or pid in set(deleted.get(owner, [])):
                continue
            screen["enabled"] = owner == active
            cfg.setdefault("screens", []).append(screen)
            existing.add(pid)
    settings["trigger_scene_screens_rev"] = 1
    return True


def migrate_alert_hardware_defaults(cfg):
    """旧 v1.3 开发配置的 90/85 默认值改为跟随硬件设计温度上限。"""
    settings = cfg.setdefault("settings", {})
    if int(settings.get("alert_hardware_defaults_rev", 0)) >= 1:
        return False
    try:
        if float(settings.get("alert_cpu_temp", 0)) == 90:
            settings["alert_cpu_temp"] = 0
        if float(settings.get("alert_gpu_temp", 0)) == 85:
            settings["alert_gpu_temp"] = 0
    except (TypeError, ValueError):
        pass
    settings.setdefault("alert_cooldown_minutes", 30)
    settings["alert_hardware_defaults_rev"] = 1
    return True


def load_config():
    ensure_data_dir()
    if os.path.isfile(CONFIG_PATH):
        with open(CONFIG_PATH, "rb") as f:
            raw_bytes = f.read()
        cfg = json.loads(raw_bytes.decode("utf-8"))
        for k, v in defaults.CONFIG.items():
            cfg.setdefault(k, copy.deepcopy(v))
        for k, v in defaults.CONFIG.get("settings", {}).items():
            cfg.setdefault("settings", {}).setdefault(k, copy.deepcopy(v))
        changed = False
        if cfg.pop("pet", None) is not None:
            changed = True  # 1.6.0：像素宠物功能已完整移除，清理旧实验数据
        if cfg.get("settings", {}).pop("scene_night_enabled", None) is not None:
            changed = True
        if cfg.get("settings", {}).pop("weather_fx", None) is not None:
            changed = True  # 已移除天气场景联动与全屏雨雪雾雷粒子
        if cfg.get("settings", {}).pop("game_assistant_enabled", None) is not None:
            changed = True  # v1.3.0 起移除游戏助手与 Steam 本地读取
        changed = normalize_runtime_fps(cfg) or changed
        changed = migrate_skin_names(cfg) or changed
        for name, skin in themes.builtin_skins().items():  # skins prontas novas aparecem sozinhas
            # 只补齐缺少的内置皮肤；用户对已有皮肤的配色、字体和装饰调整必须跨重启保留。
            # 需要还原时由主题卡片的“恢复默认”（/api/theme/reset）显式重置。
            if name not in cfg["skins"]:
                cfg["skins"][name] = copy.deepcopy(skin)
                changed = True
            elif name in themes.PRESET_THEME_SKINS and isinstance(cfg["skins"][name], dict):
                if int(skin.get("_pack_version", 1)) > int(cfg["skins"][name].get("_pack_version", 1)):
                    # 带版本的新主题皮肤（例如升级后的战术小队 HUD）首次出现时替换旧简版。
                    cfg["skins"][name] = copy.deepcopy(skin)
                    changed = True
                    continue
                # 版本升级时给已有主题补上新增的动态氛围层；配色、字体和用户已有装饰保持原样。
                decor = cfg["skins"][name].setdefault("decor", [])
                known = {d.get("style") for d in decor if isinstance(d, dict)}
                for item in skin.get("decor", ()):
                    if item.get("animated") and item.get("style") not in known:
                        decor.append(copy.deepcopy(item))
                        known.add(item.get("style"))
                        changed = True
        changed = update_builtin_presets(cfg) or changed
        changed = migrate_speed_units(cfg) or changed
        changed = remove_obsolete_widgets(cfg) or changed
        changed = migrate_lyric_widgets(cfg) or changed
        changed = migrate_auto_triggers(cfg) or changed
        changed = migrate_game_temperature_graphs(cfg) or changed
        changed = migrate_value_visualizations(cfg) or changed
        changed = migrate_fps_game_only(cfg) or changed
        changed = migrate_media_music_only(cfg) or changed
        changed = refresh_instrument_designs(cfg) or changed
        changed = migrate_slow_wide_graphs(cfg) or changed
        changed = upgrade_overlapping_builtin_layouts(cfg) or changed
        changed = add_theme_music_screens(cfg) or changed
        changed = add_missing_trigger_screens(cfg) or changed
        changed = migrate_alert_hardware_defaults(cfg) or changed
        changed = normalize_music_auto_screens(cfg) or changed
        changed = normalize_orientation_layouts(cfg) or changed
        changed = update_screen_backgrounds(cfg) or changed
        # 旧版缩进配置首次启动时自动压缩为紧凑 JSON，减少磁盘占用与后续保存耗时。
        if not changed and len(raw_bytes) > len(json.dumps(cfg, ensure_ascii=False, separators=(",", ":")).encode("utf8")) + 512:
            changed = True
        if changed:
            save_config(cfg)
        return cfg
    cfg = copy.deepcopy(defaults.CONFIG)
    save_config(cfg)
    return cfg


def save_config(cfg):
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf8") as f:
        # 紧凑 JSON 体积约为缩进版的 40–50%，主题/多屏配置越大，保存与下次启动解析越快。
        json.dump(cfg, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, CONFIG_PATH)


def dirty_rects(old, new):
    """Retângulos (x, y, w, h) que mudaram entre dois quadros nativos."""
    diff = ImageChops.difference(old, new).convert("L").point(lambda v: 255 if v > 2 else 0)
    if not diff.getbbox():
        return []
    tiles = diff.reduce(TILE)  # cada pixel = um bloco TILExTILE
    tw, th = tiles.size
    px = tiles.load()
    runs = []  # [x0, x1, y0, y1] em blocos
    open_runs = {}
    for ty in range(th):
        row_runs, tx = [], 0
        while tx < tw:
            if px[tx, ty]:
                start = tx
                while tx < tw and px[tx, ty]:
                    tx += 1
                row_runs.append((start, tx))
            tx += 1
        new_open = {}
        for span in row_runs:
            if span in open_runs:  # estende verticalmente o mesmo intervalo
                r = open_runs.pop(span)
                r[3] = ty + 1
            else:
                r = [span[0], span[1], ty, ty + 1]
                runs.append(r)
            new_open[span] = r
        open_runs = new_open
    rects = [(x0 * TILE, y0 * TILE, min((x1 - x0) * TILE, WIDTH - x0 * TILE), min((y1 - y0) * TILE, HEIGHT - y0 * TILE))
             for x0, x1, y0, y1 in runs]
    if len(rects) > MAX_RECTS:
        l, t, r, b = diff.getbbox()
        rects = [(l, t, r - l, b - t)]
    elif len(rects) > 1 and sum(w * h for _, _, w, h in rects) >= LARGE_UPDATE_AREA:
        # Animated images (for example a colour-cycling GIF) differ almost
        # everywhere inside their box. Updating a handful of striped islands
        # leaves visible seams while the next frame is still arriving. Keep
        # the whole dirty bounding box in one protocol request so the display
        # only switches to the new animation frame once that region is complete.
        l, t, r, b = diff.getbbox()
        return [(l, t, r - l, b - t)]
    out = []
    for x, y, w, h in rects:
        for yy in range(y, y + h, BAND):
            out.append((x, yy, w, min(BAND, y + h - yy)))
    return out


CHANGE_THRESHOLD = 2
SPAN_MERGE_GAP = 1


def changed_spans(old, new, threshold=CHANGE_THRESHOLD, max_gap=SPAN_MERGE_GAP):
    """Return horizontal runs of pixels that really changed between two RGB frames.

    The screen's partial update stores every row as (address, width, pixels).
    Sending one command made of these runs avoids transmitting the empty space
    between moving curves, which is the bottleneck for large music widgets.
    Runs separated by at most ``max_gap`` unchanged pixels are joined because
    omitting a new row header costs less than retransmitting the tiny gap.
    """
    old, new = old.convert("RGB"), new.convert("RGB")
    if old.size != new.size:
        raise ValueError("frames must have the same size")
    # ImageChops computes the per-channel absolute difference in C, much faster
    # than converting two full frames to integer NumPy arrays every frame.
    changed = np.asarray(ImageChops.difference(old, new)).max(axis=2) > threshold
    spans = []
    for y in np.flatnonzero(changed.any(axis=1)):
        row = changed[y]
        padded = np.concatenate(([False], row, [False]))
        edges = np.flatnonzero(padded[1:] != padded[:-1])
        run_start = run_end = None
        for start, end in zip(edges[::2].tolist(), edges[1::2].tolist()):
            if run_end is not None and start - run_end <= max_gap:
                run_end = end
            else:
                if run_end is not None:
                    spans.append((run_start, int(y), run_end - run_start))
                run_start, run_end = start, end
        if run_end is not None:
            spans.append((run_start, int(y), run_end - run_start))
    return spans


def active_theme_id(cfg):
    """返回可用的当前主题；旧配置只有皮肤时按主题专属皮肤反查。"""
    settings = cfg.get("settings", {})
    selected = str(settings.get("active_theme_id") or "")
    custom = cfg.get("custom_themes", {})
    if selected in themes.PRESET_THEMES or selected in custom:
        return selected
    skin = settings.get("skin")
    return next((tid for tid, meta in themes.PRESET_THEMES.items() if meta.get("skin") == skin), "")


def preferred_start_index(cfg):
    """启动时恢复当前主题的主屏；没有归属时再回退到第一张可轮播屏。"""
    screens = cfg.get("screens", [])
    owner = active_theme_id(cfg)
    enabled = [(i, s) for i, s in enumerate(screens)
               if s.get("enabled", True) and s.get("kind") != "device_video"]
    if owner:
        owned = [(i, s) for i, s in enabled if s.get("theme_id") == owner]
        regular = [(i, s) for i, s in owned if not s.get("auto_on_music") and not s.get("auto_on_game")]
        if regular:
            return regular[0][0]
        if owned:
            return owned[0][0]
    regular = [(i, s) for i, s in enabled if not s.get("auto_on_music") and not s.get("auto_on_game")]
    return regular[0][0] if regular else (enabled[0][0] if enabled else 0)


class Engine:
    def __init__(self):
        self.cfg = load_config()
        self.sensors = Sensors(self.cfg["settings"].get("lhm_url", "http://127.0.0.1:8085/data.json"))
        self.sensors.media.set_sync_offset(self.cfg["settings"].get("lyric_sync_offset_ms", 0))
        self.weather = Weather(self.cfg["settings"]["city"])
        self.music = MusicAnalyzer()
        self.music.start()
        self.system_alarms = SystemAlarmCenter()
        ff = self.cfg["settings"].get("ffmpeg", "") or find_turzx_dir(self.cfg["settings"].get("turzx_dir", ""))
        self.media = MediaCache(MEDIA_DIR, ff)
        self.preview_media = MediaCache(MEDIA_DIR, ff, static=True)
        self.preview_lock = threading.Lock()
        self.status = {"connected": False, "screen_id": "", "message": "正在启动…", "fps": 0, "current": 0,
                       "game_auto": False, "hourly_chime": "", "system_alerts_active": "",
                       "system_alert_current": "", "display_blanked": False}
        self.current = preferred_start_index(self.cfg)
        self.screen_started = time.time()
        self.pinned = None          # índice fixado manualmente (pausa o carrossel)
        self._game_auto_active = False
        self._game_auto_return = None
        self._game_last_seen = 0.0
        self._game_auto_checked = 0.0
        self._game_detected = False
        self._hourly_cache = {}
        self._hourly_running = False
        self._alert_queue = []
        self._alert_current = None
        self._alert_until = 0.0
        self._system_alert_running = False
        self._system_active = []
        self._battery_checked = -1e9
        self._battery_value = None
        self._scene_target = None
        self._scene_return = None
        self._scene_last_active = 0.0
        self._music_explicitly_stopped = False
        self._wallpaper = ""
        self._wallpaper_error = ""
        self.last_frame = None      # último quadro lógico enviado (para a prévia ao vivo)
        self._force_full = True
        self._brightness_sent = None
        self._stop = threading.Event()
        self._ops = queue.Queue()     # comandos do editor executados pela thread da tela
        self._video = None          # (índice da tela, nome do arquivo na tela) tocando agora
        self.video_errors = {}      # índice da tela -> mensagem
        self._video_failed = None
        self._shown = None          # última tela exibida (para detectar a troca e fazer o fade)
        self._blanked = False       # tela apagada (PC desligando/suspenso)
        self.timing = {"start": time.time()}  # tempos de abertura (diagnóstico)
        self.thread = threading.Thread(target=self._run, daemon=True)

    # ------------------------------------------------------------- configuração

    def update_config(self, cfg):
        previous_theme = active_theme_id(self.cfg)
        cfg.get("settings", {}).pop("game_assistant_enabled", None)
        remember_theme_deletions(self.cfg, cfg)
        remove_obsolete_widgets(cfg)
        migrate_lyric_widgets(cfg)
        migrate_auto_triggers(cfg)
        migrate_game_temperature_graphs(cfg)
        migrate_value_visualizations(cfg)
        migrate_fps_game_only(cfg)
        migrate_media_music_only(cfg)
        refresh_instrument_designs(cfg)
        migrate_slow_wide_graphs(cfg)
        upgrade_overlapping_builtin_layouts(cfg)
        normalize_runtime_fps(cfg)
        add_missing_trigger_screens(cfg)
        migrate_alert_hardware_defaults(cfg)
        normalize_music_auto_screens(cfg)
        normalize_orientation_layouts(cfg)
        save_config(cfg)
        self.cfg = cfg
        self._hourly_cache.clear()
        self.sensors.media.set_sync_offset(cfg["settings"].get("lyric_sync_offset_ms", 0))
        current_theme = active_theme_id(cfg)
        if current_theme and current_theme != previous_theme:
            # 应用或删除主题后立即从该主题主屏开始，并清除上一主题的临时场景返回点。
            self.current = preferred_start_index(cfg)
            self.screen_started = time.time()
            self.pinned = None
            self._scene_target = None
            self._scene_return = None
            self._game_auto_active = False
            self._game_auto_return = None
            self._game_detected = False
        self.weather.set_city(cfg["settings"]["city"])
        self._force_full = True
        self._brightness_sent = None
        self._video_failed = None
        self.video_errors = {}

    def skin_for(self, screen):
        skins = self.cfg["skins"]
        name = screen.get("skin") or self.cfg["settings"].get("skin")
        return skins.get(name) or next(iter(skins.values()))

    def logical_size(self):
        return ROTATIONS.get(self.cfg["settings"].get("orientation"), ROTATIONS["landscape"])[0]

    def context(self, screen, media, editor=False):
        values = self.sensors.snapshot()
        values.update(self.weather.values)
        values.update(self.music.snapshot())
        if editor:
            values = editor_preview_values(values)
            history = editor_preview_history(self.sensors.history)
        else:
            history = self.sensors.history
        return renderer.Context(values, history, self.weather.forecast, self.skin_for(screen), media,
                                self.sensors.drives, preview=media is self.preview_media)

    def render_preview(self, index):
        screens = self.cfg["screens"]
        if not screens:
            return Image.new("RGB", self.logical_size(), "black")
        screen = screens[max(0, min(index, len(screens) - 1))]
        if screen.get("kind") == "device_video":  # a prévia mostra o primeiro quadro do vídeo
            screen = {"background": {"type": "media", "file": screen.get("file"), "fit": "cover",
                                     "color1": "#000000"}, "widgets": []}
        with self.preview_lock:
            img = renderer.render(screen, self.logical_size(), self.context(screen, self.preview_media))
            self.preview_media.sweep()
        return img

    def render_editor_preview(self, index):
        """网页编辑舞台专用：用真实配置和参考读数渲染；不读取实体 last_frame，也不影响副屏轮播。"""
        screens = self.cfg["screens"]
        if not screens:
            return Image.new("RGB", self.logical_size(), "black")
        screen = screens[max(0, min(index, len(screens) - 1))]
        if screen.get("kind") == "device_video":
            screen = {"background": {"type": "media", "file": screen.get("file"), "fit": "cover", "color1": "#000000"},
                      "widgets": []}
        with self.preview_lock:
            img = renderer.render(screen, self.logical_size(), self.context(screen, self.preview_media, editor=True))
            self.preview_media.sweep()
        return img

    # ------------------------------------------------------------- carrossel

    def active_screens(self):
        # 游戏屏、音乐屏默认都不占普通轮播，只由场景检测临时切入；手动 pin 仍可强制显示。
        return [i for i, s in enumerate(self.cfg["screens"]) if s.get("enabled", True)
                and not s.get("auto_on_game") and not s.get("auto_on_music")]

    def goto(self, index):
        if 0 <= index < len(self.cfg["screens"]):
            self.current, self.screen_started = index, time.time()

    def step(self, delta):
        act = self.active_screens()
        if not act:
            return
        # 从临时场景/隐藏屏退出后按方向进入普通轮播的第一屏或最后一屏。
        pos = act.index(self.current) if self.current in act else (-1 if delta > 0 else 0)
        self.goto(act[(pos + delta) % len(act)])

    def _hourly_chime_screen(self):
        """整点前 5 秒返回当前主题的覆盖屏；不修改 current/pinned/场景状态。"""
        try:
            chime_seconds = max(2, min(60, int(float(self.cfg.get("settings", {}).get("hourly_chime_seconds", 5)))))
        except (TypeError, ValueError):
            chime_seconds = 5
        if self.cfg.get("settings", {}).get("hourly_chime", "global") != "global" or not hourly_chime.is_chime_time(time.localtime(), chime_seconds):
            if self._hourly_running:
                self._hourly_running = False
                self._force_full = True
            self.status["hourly_chime"] = ""
            return None
        owner = active_theme_id(self.cfg) or "apple"
        settings = self.cfg.get("settings", {})
        screens = self.cfg.get("screens", [])
        owned = [s for s in screens if s.get("theme_id") == owner and s.get("enabled", True) and s.get("kind") != "device_video"]
        regular = [s for s in owned if not s.get("auto_on_music") and not s.get("auto_on_game")]
        base = (regular or owned or screens or [{}])[0]
        skin_name = base.get("skin") or settings.get("skin") or ""
        portrait = orientation_mode(settings.get("orientation")) == "portrait"
        key = (owner, skin_name, portrait, json.dumps(base.get("background"), sort_keys=True, ensure_ascii=False),
               json.dumps(base.get("bg_decor", []), sort_keys=True, ensure_ascii=False))
        screen = self._hourly_cache.get(key)
        if screen is None:
            meta = self.cfg.get("custom_themes", {}).get(owner) or themes.PRESET_THEMES.get(owner) or {}
            theme_name = str(meta.get("name") or "TURZX").removesuffix("主题")
            skin = self.cfg.get("skins", {}).get(skin_name, {})
            screen = hourly_chime.build(owner, theme_name, skin_name, skin, base.get("background", {"type": "gradient", "color1": "$bg1", "color2": "$bg2"}), base.get("bg_decor"), portrait)
            self._hourly_cache = {key: screen}
        if not self._hourly_running:
            self._hourly_running = True
            self._force_full = True
        self.status["hourly_chime"] = time.strftime("%H:00")
        return screen

    def _system_alert_screen(self, now):
        """显示排队中的系统警报；同一主题背景与字体，高对比警示版式。"""
        if not self.cfg.get("settings", {}).get("system_alerts_enabled", True) and (self._alert_current or {}).get("id") != "test":
            self._alert_current = None
            self._alert_queue.clear()
            self.status["system_alert_current"] = ""
            if self._system_alert_running:
                self._system_alert_running = False
                self._force_full = True
            return None
        if self._alert_current is not None and now >= self._alert_until:
            self._alert_current = None
            self.status["system_alert_current"] = ""
            if self._system_alert_running:
                self._system_alert_running = False
                self._force_full = True
        if self._alert_current is None and self._alert_queue:
            self._alert_current = self._alert_queue.pop(0)
            try:
                seconds = max(3, min(120, int(float(self.cfg.get("settings", {}).get("alert_duration_seconds", 10)))))
            except (TypeError, ValueError):
                seconds = 10
            self._alert_until = now + seconds
        alert = self._alert_current
        if alert is None:
            return None
        if not self._system_alert_running:
            self._system_alert_running = True
            self._force_full = True
        self.status["system_alert_current"] = alert["title"] + " · " + alert["value"]
        owner = active_theme_id(self.cfg) or "apple"
        settings = self.cfg.get("settings", {})
        screens = self.cfg.get("screens", [])
        owned = [s for s in screens if s.get("theme_id") == owner and s.get("enabled", True) and s.get("kind") != "device_video"]
        regular = [s for s in owned if not s.get("auto_on_music") and not s.get("auto_on_game")]
        base = (regular or owned or screens or [{}])[0]
        skin_name = base.get("skin") or settings.get("skin") or ""
        meta = self.cfg.get("custom_themes", {}).get(owner) or themes.PRESET_THEMES.get(owner) or {}
        theme_name = str(meta.get("name") or "TURZX").removesuffix("主题")
        skin = self.cfg.get("skins", {}).get(skin_name, {})
        portrait = orientation_mode(settings.get("orientation")) == "portrait"
        active = list(self._system_active or [])
        if all(a.get("id") != alert.get("id") for a in active):
            active.insert(0, alert)
        return build_system_warning(active, theme_name, skin_name, skin,
                                    base.get("background", {"type": "gradient", "color1": "$bg1", "color2": "$bg2"}),
                                    base.get("bg_decor"), portrait)

    def test_system_alert(self):
        self._alert_current = {"id": "test", "severity": "warning", "title": "系统警报测试", "value": "TEST",
                               "detail": "这是一条主题化系统警告预览，不是真实硬件故障。"}
        self._alert_until = time.monotonic() + 8.0
        self._system_alert_running = False
        self._force_full = True
        return {"ok": True, "seconds": 8}

    def _game_preset_index(self):
        screens = self.cfg.get("screens", [])
        wanted = str(self.cfg.get("settings", {}).get("game_auto_screen") or "")
        if wanted.startswith("index:"):
            try:
                i = int(wanted.split(":", 1)[1])
                if 0 <= i < len(screens) and screens[i].get("enabled", True) and screens[i].get("kind") != "device_video":
                    return i
            except ValueError:
                pass
        elif wanted:
            for i, screen in enumerate(screens):
                if screen.get("enabled", True) and screen.get("kind") != "device_video" and screen.get("preset_id") == wanted:
                    return i
        for i, screen in enumerate(screens):
            if not screen.get("enabled", True) or screen.get("kind") == "device_video":
                continue
            flag = screen.get("auto_on_game")
            if flag is True or (flag is None and (screen.get("preset_id") == "game" or screen.get("name") == "游戏战局")):
                return i
        return None

    def _game_activity(self):
        """返回（是否正在游戏, 应用名）。有可信 FPS 时以帧率为准，否则用全屏前台兜底。"""
        values = self.sensors.snapshot()
        fps = values.get("fps")
        app = str(values.get("fps_app") or "").strip()
        # 只有“已知游戏进程 + 正帧率”同时成立才算游戏。仅凭一个没有归属的
        # Afterburner 帧率（或残留的进程名）容易把音乐播放误判成游戏并抢走音乐屏。
        numeric = isinstance(fps, (int, float)) and not isinstance(fps, bool) and fps > 0
        if numeric and app not in ("", "—"):
            return True, app
        fallback = fps_detect.foreground_game_name()
        return bool(fallback), fallback

    def _game_is_running(self):
        return self._game_activity()[0]

    def _restore_after_game(self):
        previous = self._game_auto_return
        self._game_auto_active = False
        self._game_auto_return = None
        self.status["game_auto"] = False
        if self.status.get("scene_auto") == "游戏 → 游戏屏": self.status["scene_auto"] = ""
        if self.pinned is None and previous is not None and 0 <= previous < len(self.cfg["screens"]):
            self.current = previous
            self.screen_started = time.time()  # 返回后完整展示一轮，轮播再继续
        elif self.pinned is None:
            self.screen_started = time.time()

    def _update_game_auto(self):
        now = time.monotonic()
        if now - self._game_auto_checked < 0.25:
            return
        self._game_auto_checked = now
        target = self._game_preset_index()
        running, _app = self._game_activity()
        # 即使游戏联动关闭或没有可用游戏屏，也记录游戏占用，防止环境声被误判成音乐。
        self._game_detected = running
        if not self.cfg.get("settings", {}).get("scene_auto_enabled", True):
            if self._game_auto_active: self._restore_after_game()
            return
        if running:
            self._game_last_seen = now
            if self.pinned is None and target is not None:
                if not self._game_auto_active:
                    # 保存进入游戏前的屏幕；若用户指定的是普通轮播屏且当前正好在该屏，
                    # 也要进入游戏锁定状态，否则停留时长到期后会被轮播切走。
                    self._game_auto_return = self.current if self.current != target else None
                    self._scene_target = None; self._scene_return = None
                    self.current = target
                    self.screen_started = time.time()
                    self._game_auto_active = True
                    self.status["game_auto"] = True
                    self.status["scene_auto"] = "游戏 → 游戏屏"
            return
        if self._game_auto_active and (now - self._game_last_seen >= 2.0 or target is None):
            self._restore_after_game()

    # ------------------------------------------------------------- 趣味实验室

    def _scene_rule(self):
        st = self.cfg.get("settings", {})
        self._music_explicitly_stopped = False
        # 游戏拥有最高优先级：游戏环境声会进入系统回环，不能据此切到音乐屏。
        if self._game_detected:
            return None
        # 设置页“音乐触发”总开关：同时控制网易云和声卡回环检测到的其它音乐。
        if not st.get("netease_auto_enabled", True):
            return None
        screens = self.cfg.get("screens", [])
        def find(words, role=None):
            enabled = [(i, s) for i, s in enumerate(screens)
                       if s.get("enabled", True) and s.get("kind") != "device_video"]
            # 先按明确的音乐角色/音乐触发标记选择。名称只能作为旧配置的兜底，
            # 否则“舞台中心”“天气舞台”等普通主题屏会抢先于真正的音乐屏。
            if role:
                for i, s in enabled:
                    if s.get("auto_on_music") is False:
                        continue
                    if s.get("theme_role") == role or s.get("auto_on_music") is True:
                        return i
            for i, s in enabled:
                if s.get("auto_on_music") is False:
                    continue
                explicit_other_role = s.get("theme_role") not in (None, "", "music")
                if explicit_other_role or s.get("auto_on_game"):
                    continue
                if any(k in (s.get("name") or "") for k in words):
                    return i
            return None
        # 游戏联动由 _update_game_auto 独立处理；这里只认真实音乐播放器的官方播放状态。
        # 不能把声卡回环当作“正在放音乐”：游戏音效、视频、语音和提示音同样会被采集到。
        media = self.sensors.media.snapshot()
        media_status = str(media.get("media_status") or "")
        media_app = str(media.get("media_app") or "")
        media_playing = media_status in ("播放中", "正在播放", "Playing")
        is_netease = media_app.startswith("网易云音乐")
        has_track = bool(str(media.get("media_title") or media.get("media_artist") or "").strip())
        # 网易云继续使用其 SMTC 状态；其它已知音乐软件也必须处于明确播放状态并带曲目信息。
        # 暂停、停止、无媒体或仅有声音电平时一律退出音乐场景。
        netease_playing = is_netease and media_playing and has_track
        other_music_playing = ((not is_netease) and media_playing and has_track
                               and any(media_app.startswith(name) for name in MUSIC_PLAYER_NAMES))
        # 已知音乐软件明确报告暂停/停止时退出宽限要短；空采样或切换瞬间仍保留 2.5 秒防抖。
        self._music_explicitly_stopped = ((is_netease or any(media_app.startswith(name) for name in MUSIC_PLAYER_NAMES))
                                          and not media_playing and media_status in ("已暂停", "Paused", "已停止", "Stopped", "未播放", "Closed"))
        if netease_playing or other_music_playing:
            preferred = st.get("netease_auto_screen") or ""
            if preferred:
                chosen = next((i for i, s in enumerate(screens) if s.get("enabled", True) and s.get("preset_id") == preferred
                               and s.get("kind") != "device_video"), None)
                if chosen is not None:
                    return ("网易云 → 音乐屏" if netease_playing else "音乐 → 音乐屏"), chosen
            i = find(("音乐", "舞台", "声波", "回响"), "music")
            if i is not None: return ("网易云 → 音乐屏" if netease_playing else "音乐 → 音乐屏"), i
        return None

    def _update_scene_auto(self):
        now = time.monotonic()
        if now - getattr(self, "_scene_checked", 0.0) < .25: return
        self._scene_checked = now; rule = self._scene_rule(); target = rule[1] if rule else None
        if target is not None and self.pinned is None and not self._game_auto_active:
            self._scene_last_active = now
            if self._scene_target is None: self._scene_return = self.current
            self._scene_target = target; self.current = target; self.screen_started = time.time(); self.status["scene_auto"] = rule[0]
        elif target is None and self._scene_target is not None:
            # 退出宽限：短暂空采样或窗口状态切换不能把正在播放的音乐屏切走。
            grace = 0.0 if (self._game_detected or self._music_explicitly_stopped) else 2.5
            if now - self._scene_last_active < grace:
                return
            if self.pinned is None and self._scene_return is not None and self._scene_return < len(self.cfg["screens"]):
                self.current = self._scene_return; self.screen_started = time.time()
            self._scene_target = None; self._scene_return = None; self.status["scene_auto"] = ""

    def _pick_screen(self):
        n = len(self.cfg["screens"])
        now_mono = time.monotonic()
        sensor_values = self.sensors.snapshot()
        if now_mono - self._battery_checked >= 5.0:
            self._battery_checked = now_mono
            try:
                self._battery_value = psutil.sensors_battery()
            except (AttributeError, OSError):
                self._battery_value = None
        new_alerts, self._system_active = self.system_alarms.evaluate(
            sensor_values, self.cfg.get("settings", {}), now_mono, self._battery_value)
        self.status["system_alert_limits"] = dict(self.system_alarms.limits)
        self._alert_queue.extend(a for a in new_alerts if all(q.get("id") != a.get("id") for q in self._alert_queue)
                                 and (self._alert_current or {}).get("id") != a.get("id"))
        self.status["system_alerts_active"] = " · ".join(a["title"] for a in self._system_active)
        self._update_game_auto()
        if not self._game_auto_active: self._update_scene_auto()
        warning = self._system_alert_screen(now_mono)
        if warning is not None:
            return warning
        chime = self._hourly_chime_screen()
        if chime is not None:
            return chime
        if self._game_auto_active and self.pinned is None and self.current < n:
            return self.cfg["screens"][self.current]
        if self._scene_target is not None and self.pinned is None and self._scene_target < n:
            return self.cfg["screens"][self._scene_target]
        if self.pinned is not None and self.pinned < n:
            self.current = self.pinned
        else:
            act = self.active_screens()
            if self.current >= n or self.current not in act:
                self.step(1)
                if self.current not in act:
                    return None
            elif self.cfg["settings"].get("carousel", True):
                dur = float(self.cfg["screens"][self.current].get("duration", 15))
                if len(act) > 1 and time.time() - self.screen_started >= dur:
                    self.step(1)
        return self.cfg["screens"][self.current] if n else None

    # ------------------------------------------------------------- comandos para a tela

    # ------------------------------------------------------------- apagar/reacender

    def blank(self, timeout=4.0):
        """Apaga a tela (brilho zero e imagem preta). Usado ao desligar, suspender ou sair do app:
        muitas placas-mãe mantêm a USB alimentada e a tela ficaria mostrando o último quadro."""
        self._blanked = True
        self.status["display_blanked"] = True

        def off(lcd):
            if self._video:
                lcd.stop_media()
                self._video = None
            lcd.set_brightness(0)
            lcd.show_full(Image.new("RGB", (WIDTH, HEIGHT), "black"))

        try:
            self.device_call(off, timeout)
        except Exception as e:
            print(time.ctime(), "关闭副屏时出错：", e)

    def wake(self):
        """Volta da suspensão: reacende e redesenha tudo."""
        self._blanked = False
        self.status["display_blanked"] = False
        self._brightness_sent = None
        self._force_full = True
        self._shown = None

    def device_call(self, fn, timeout=180):
        """Executa fn(tela) na thread que controla a porta serial e devolve o resultado."""
        if not self.status.get("connected"):
            raise RuntimeError("副屏已断开连接")
        box, done = {}, threading.Event()
        self._ops.put((fn, box, done))
        if not done.wait(timeout):
            raise RuntimeError("副屏响应超时")
        if "error" in box:
            raise box["error"]
        return box.get("result")

    def _run_ops(self, lcd):
        while not self._ops.empty():
            fn, box, done = self._ops.get()
            try:
                box["result"] = fn(lcd)
            except Exception as e:
                box["error"] = e
            done.set()

    def install_wallpaper(self, filename):
        """把媒体库视频转换并写入副屏当前活动存储（优先 MicroSD），成功后立即设为动态壁纸。"""
        src = os.path.join(MEDIA_DIR, os.path.basename(filename or ""))
        if not os.path.isfile(src):
            raise RuntimeError("媒体库中未找到该视频")
        ff = self.media.ffmpeg
        if not ff:
            raise RuntimeError("未检测到 ffmpeg，无法转换新视频。请在“设置 → ffmpeg 路径”指定 ffmpeg.exe，或把 ffmpeg 加入 PATH。")
        name, path = convert_for_device(src, self.cfg["settings"].get("orientation", "landscape"), ff, DEVICE_CACHE)
        size = os.path.getsize(path)
        def upload(lcd):
            files = lcd.list_videos()
            if name in files and lcd.file_size(name) == size:
                return
            if name in files:
                lcd.delete_video(name)
            free_kb = lcd.storage()[2]
            if size > (free_kb - 64) * 1024:
                raise RuntimeError(f"副屏存储空间不足：需要 {size // 1024} KB，可用 {free_kb} KB")
            self.status["message"] = f"正在写入动态壁纸（{size // 1024} KB）…"
            lcd.upload_video(name, open(path, "rb").read())
        self.device_call(upload, timeout=600)
        self._wallpaper_error = ""; self._wallpaper = name
        return {"ok": True, "name": name, "size": size, "store": "MicroSD"}

    def _show_device_video(self, lcd, screen):
        """Garante o vídeo na memória da tela e manda tocar. Retorna False se não der."""
        key = (self.current, screen.get("file"), self.cfg["settings"].get("orientation"))
        if self._video == key:
            return True
        if self._video_failed == key:  # não insiste até a configuração mudar
            return False
        src = os.path.join(MEDIA_DIR, screen.get("file") or "")
        try:
            if not os.path.isfile(src):
                raise RuntimeError("未找到媒体文件")
            ff = self.media.ffmpeg  # só é preciso para converter um vídeo novo
            name, path = convert_for_device(src, self.cfg["settings"].get("orientation"), ff, DEVICE_CACHE)
            size = os.path.getsize(path)
            if name in lcd.list_videos() and lcd.file_size(name) != size:
                lcd.delete_video(name)  # sobra de um envio interrompido
            if name not in lcd.list_videos():
                free_kb = lcd.storage()[2]
                if size > (free_kb - 64) * 1024:
                    free_kb = self._free_old_videos(lcd, keep=name)
                if size > (free_kb - 64) * 1024:
                    raise RuntimeError(f"副屏空间不足：需要 {size // 1024} KB，可用 {free_kb} KB")
                self.status["message"] = f"正在向副屏发送视频（{size // 1024} KB）…"
                lcd.upload_video(name, open(path, "rb").read())
            fade = self._fade_wanted()
            if fade:
                self._fade(lcd, out=True)
            lcd.play_video(name)
            if fade:
                time.sleep(0.25)  # a tela leva um instante para mostrar o 1º quadro
                self._fade(lcd, out=False)
            self._shown = self.current
            self._video = key
            self.video_errors.pop(self.current, None)
            self.status["message"] = "已连接"
            return True
        except Exception as e:
            self._video_failed = key
            self.video_errors[self.current] = str(e)
            self.status["message"] = f"视频：{e}"
            print("副屏视频：", e)
            return False

    def _free_old_videos(self, lcd, keep):
        """Apaga da tela vídeos que o próprio app enviou e que nenhuma tela usa mais."""
        orientation = self.cfg["settings"].get("orientation")
        wanted = {keep}
        for sc in self.cfg["screens"]:
            src = os.path.join(MEDIA_DIR, sc.get("file") or "")
            if sc.get("kind") == "device_video" and os.path.isfile(src):
                wanted.add(device_video_name(src, orientation))
        ours = set(os.listdir(DEVICE_CACHE)) if os.path.isdir(DEVICE_CACHE) else set()
        for f in lcd.list_videos():
            if f in ours and f not in wanted:
                lcd.delete_video(f)
                os.remove(os.path.join(DEVICE_CACHE, f))
        return lcd.storage()[2]

    # ------------------------------------------------------------- transição

    def _transition_mode(self):
        mode = self.cfg["settings"].get("transition", "fade")
        if mode == "random":
            return random.choice(("fade",) + VISUAL_TRANSITIONS)
        return mode

    def _fade_wanted(self):
        # 设备内存视频无法逐像素揭示，使用亮度淡入淡出作为通用过渡。
        return self._transition_mode() != "none" and self._shown is not None

    @staticmethod
    def _mask_spans(mask):
        spans = []
        for y in np.flatnonzero(mask.any(axis=1)):
            row = mask[y]
            padded = np.concatenate(([False], row, [False]))
            edges = np.flatnonzero(padded[1:] != padded[:-1])
            for start, end in zip(edges[::2].tolist(), edges[1::2].tolist()):
                spans.append((start, int(y), end - start))
        return spans

    def _visual_transition(self, lcd, old_native, new_native, mode, duration=0.65, steps=12):
        """按几何顺序逐步揭示新帧；每个像素只从旧帧变为新帧一次。"""
        h, w = new_native.height, new_native.width
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        cx, cy = (w - 1) / 2.0, (h - 1) / 2.0
        previous = np.zeros((h, w), dtype=bool)
        started = time.perf_counter()
        for step in range(1, steps + 1):
            p = step / steps
            if mode == "wipe_right":
                mask = xx <= (w - 1) * p
            elif mode == "wipe_left":
                mask = xx >= (w - 1) * (1.0 - p)
            elif mode == "wipe_down":
                mask = yy <= (h - 1) * p
            elif mode == "wipe_up":
                mask = yy >= (h - 1) * (1.0 - p)
            elif mode == "center":
                mask = np.abs(xx - cx) <= p * w / 2.0
            elif mode == "iris":
                rr = ((xx - cx) / (w / 2.0)) ** 2 + ((yy - cy) / (h / 2.0)) ** 2
                mask = rr <= p * p * 2.0
            else:  # diagonal
                mask = xx / max(1, w - 1) + yy / max(1, h - 1) <= p * 2.0
            newly = mask & ~previous
            spans = self._mask_spans(newly)
            if spans:
                lcd.show_spans(new_native, spans)
            previous = mask
            delay = started + duration * p - time.perf_counter()
            if delay > 0:
                time.sleep(delay)

    def _fade(self, lcd, out, duration=0.35, steps=10):
        """Apaga ou acende o brilho em degraus: esconde o desenho de cima para baixo da tela nova."""
        full = int(self.cfg["settings"].get("brightness", 60))
        for i in range(1, steps + 1):
            frac = i / steps
            lcd.set_brightness(round(full * (1 - frac if out else frac)))
            time.sleep(duration / steps)

    def _leave_device_video(self, lcd):
        stopped = False
        if self._video:
            lcd.stop_media()  # 0x79 (parar vídeo) + 0x96: só o 0x96 não interrompe o vídeo da tela
            self._video = None
            self._force_full = True
            stopped = True
        return stopped

    # ------------------------------------------------------------- laço principal

    def start(self):
        self.thread.start()

    def stop(self):
        self._stop.set()
        self.music.stop()
        self.sensors.stop()

    def _run(self):
        while not self._stop.is_set():
            try:
                self.status.update(message="正在查找副屏…")
                lcd = TurzxScreen(self.cfg["settings"].get("port") or None)
                self.status.update(screen_id=lcd.hello(), connected=True, message="已连接")
                self.timing.setdefault("connected", round(time.time() - self.timing["start"], 2))
                lcd.stop_media()
                self._video = None
                self._shown = None
                self._force_full = True
                self._brightness_sent = None
                self._loop(lcd)
                lcd.close()  # parada pedida: libera a porta para outra instância
            except turzx_screen.ScreenDesync as e:
                self.status.update(connected=False, message="副屏失去同步，正在重启…")
                print(time.ctime(), "副屏：", e, "- 正在重启")
                try:
                    lcd.restart()
                    lcd.close()
                except Exception:
                    pass
                time.sleep(12)
            except Exception as e:
                msg = str(e)
                if "PermissionError" in msg or "Acesso negado" in msg or "Access is denied" in msg:
                    msg = ("副屏串口正在被其他程序占用。请从托盘完全退出官方 TURZX 应用，"
                           "并取消它的 Windows 开机自启。")
                self.status.update(connected=False, message=f"已断开：{msg}")
                if msg != getattr(self, "_last_error", None):  # registra cada erro uma vez
                    print(time.ctime(), "副屏：", msg)
                    self._last_error = msg
                if "占用" in msg:  # a tela de inicialização está liberando a porta
                    time.sleep(1)
                    continue
                try:
                    lcd.close()
                except Exception:
                    pass
                time.sleep(3)

    def _loop(self, lcd):
        native_old = None
        t_fps, frames = time.perf_counter(), 0
        while not self._stop.is_set():
            t0 = time.perf_counter()
            st = self.cfg["settings"]
            if self._blanked:  # PC desligando/suspenso: a tela fica apagada, sem novos quadros
                self._run_ops(lcd)
                time.sleep(0.2)
                continue
            drawn = native_old is not None or self._video  # acende só depois de haver algo na tela
            if self._brightness_sent != st.get("brightness") and drawn:
                lcd.set_brightness(int(st.get("brightness", 60)))
                self._brightness_sent = st.get("brightness")
            self._run_ops(lcd)
            if self._wallpaper:
                key = ("wallpaper", self._wallpaper)
                if self._video != key:
                    try:
                        if self._video: lcd.stop_media()
                        lcd.set_brightness(int(st.get("brightness", 60)))
                        lcd.play_video(self._wallpaper)
                        self._video = key; self._shown = None; self._wallpaper_error = ""
                        self.status["message"] = f"动态壁纸：{self._wallpaper}"
                    except Exception as e:
                        self._wallpaper_error = str(e); self._wallpaper = ""; self._video = None
                        self.status["message"] = f"动态壁纸播放失败：{e}"
                        print("动态壁纸：", e)
                self.status["wallpaper"] = self._wallpaper; self._run_ops(lcd)
                time.sleep(.12); continue
            self.status["wallpaper"] = ""
            screen = self._pick_screen()
            if screen is None:
                time.sleep(0.5)
                continue
            if screen.get("kind") == "device_video":
                if not self._show_device_video(lcd, screen):
                    if self.pinned is None:
                        self.step(1)  # pula a tela com problema
                    time.sleep(1)
                self.status["current"] = self.current
                time.sleep(0.1)
                continue
            switching = self._shown != self.current
            mode = self._transition_mode() if switching and self._shown is not None else "none"
            fade = mode == "fade"
            if fade:
                self._fade(lcd, out=True)
            left_video = self._leave_device_video(lcd)
            size, rot = ROTATIONS.get(st.get("orientation"), ROTATIONS["landscape"])
            frame = renderer.render(screen, size, self.context(screen, self.media))
            if turzx_screen.TRACE["on"]:  # contador grande para cruzar com o registro
                from PIL import ImageDraw
                self._trace_n = getattr(self, "_trace_n", 0) + 1
                ImageDraw.Draw(frame).rectangle([0, 0, 170, 44], fill="black")
                ImageDraw.Draw(frame).text((6, 4), f"{self._trace_n} {time.strftime('%H:%M:%S')}",
                                           font=renderer.font("consola.ttf", 26), fill="yellow")
            self.media.sweep()
            self.last_frame = frame
            native = frame.rotate(rot, expand=True) if rot else frame
            if self._force_full or native_old is None:
                lcd.show_full(native)
                self._force_full = False
            elif mode in VISUAL_TRANSITIONS and not left_video:
                self._visual_transition(lcd, native_old, native, mode)
            else:
                spans = changed_spans(native_old, native)
                if spans:
                    lcd.show_spans(native, spans)
            native_old = native
            if "first_frame" not in self.timing:
                self.timing["first_frame"] = round(time.time() - self.timing["start"], 2)
            if fade:
                self._fade(lcd, out=False)
            self._shown = self.current
            self.status["current"] = self.current
            frames += 1
            now = time.perf_counter()
            if now - t_fps >= 2:
                self.status["fps"] = round(frames / (now - t_fps), 1)
                t_fps, frames = now, 0
            deadline = t0 + 1.0 / TARGET_FPS
            remaining = deadline - time.perf_counter()
            if remaining > 0.002:
                time.sleep(remaining - 0.002)
            # Windows 的普通 sleep 会多睡几毫秒，30 帧目标下这点误差就足以
            # 把实测帧率拉到 28 左右。最后 2 ms 精确等到截止时间，保持稳定节拍。
            while time.perf_counter() < deadline:
                pass
