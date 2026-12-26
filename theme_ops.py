"""预设与自定义主题的事务操作。

所有函数接收配置快照、返回新配置，不直接读写磁盘或 HTTP；路由层只负责解析参数、
调用这里并交给 Engine 持久化。这样主题切换、皮肤归属和屏幕启用状态只有一套规则。
"""
import copy
import time

import preset_designs
import themes


class ThemeError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _clone(cfg):
    return copy.deepcopy(cfg)


def _custom_ids(cfg):
    return set(cfg.get("custom_themes", {}))


def _owner_screens(cfg, theme_id):
    return [s for s in cfg.get("screens", []) if s.get("theme_id") == theme_id]


def _primary_index(cfg, theme_id, fallback=0):
    index = next((i for i, s in enumerate(cfg.get("screens", [])) if s.get("theme_id") == theme_id), None)
    if index is not None:
        return index
    return max(0, min(int(fallback), len(cfg.get("screens", [])) - 1))


def _unique_skin_name(cfg, name):
    candidate, n = name + " · 皮肤", 2
    while candidate in cfg.setdefault("skins", {}):
        candidate = f"{name} · 皮肤 {n}"
        n += 1
    return candidate


def _theme_name_reserved(cfg, name, exclude=""):
    names = {meta["name"] for meta in themes.PRESET_THEMES.values()}
    names.update(meta.get("name") for tid, meta in cfg.get("custom_themes", {}).items() if tid != exclude)
    return name in names


def _select_owner(cfg, theme_id, skin_name=""):
    """只启用当前主题拥有的屏幕；自建无归属屏幕保持原状态。"""
    custom_ids = _custom_ids(cfg)
    for screen in cfg.get("screens", []):
        owner = screen.get("theme_id")
        if owner in themes.PRESET_THEMES or owner in custom_ids:
            screen["enabled"] = owner == theme_id
            if owner == theme_id and skin_name:
                screen["skin"] = skin_name
        elif screen.get("preset_id") in themes.PRESET_REVISIONS:
            screen["theme_id"] = "legacy"
            screen["enabled"] = False


def catalog(cfg):
    out = preset_designs.catalog()
    for tid, meta in cfg.get("custom_themes", {}).items():
        out.append({"id": tid, "name": meta.get("name", "自定义主题"), "skin": meta.get("skin", ""),
                    "description": meta.get("description", "自定义主题"), "custom": True,
                    "screens": [s.get("name", "") for s in _owner_screens(cfg, tid)]})
    return out


def apply(cfg, theme_id):
    cfg = _clone(cfg)
    custom = cfg.get("custom_themes", {}).get(theme_id)
    if custom:
        skin_name = custom.get("skin", "")
        if skin_name not in cfg.get("skins", {}):
            raise ThemeError("自定义主题的皮肤已丢失", 404)
        cfg["settings"]["skin"] = skin_name
        cfg["settings"]["active_theme_id"] = theme_id
        _select_owner(cfg, theme_id, skin_name)
        owned = _owner_screens(cfg, theme_id)
        return {"config": cfg, "index": _primary_index(cfg, theme_id), "updated": len(owned), "skin": skin_name}

    meta = themes.PRESET_THEMES.get(theme_id)
    pack = themes.pack(meta["skin"]) if meta else None
    if not meta or not pack:
        raise ThemeError("未找到预设主题", 404)
    skin_name = meta["skin"]
    cfg.setdefault("skins", {}).setdefault(skin_name, copy.deepcopy(pack["skin"]))
    cfg["settings"]["skin"] = skin_name
    cfg["settings"]["active_theme_id"] = theme_id
    _select_owner(cfg, theme_id, skin_name)
    existing = {s.get("preset_id") for s in cfg.get("screens", [])}
    deleted = set(cfg.get("settings", {}).get("theme_deleted", {}).get(theme_id, []))
    designs = preset_designs.build_theme(theme_id)
    missing = [s for s in designs if s.get("preset_id") not in existing and s.get("preset_id") not in deleted]
    cfg.setdefault("screens", []).extend(missing)
    updated = sum(1 for s in cfg["screens"] if s.get("theme_id") == theme_id and s.get("enabled"))
    primary = designs[0]["preset_id"] if designs else ""
    index = next((i for i, s in enumerate(cfg["screens"]) if s.get("preset_id") == primary), _primary_index(cfg, theme_id))
    return {"config": cfg, "index": index, "updated": updated, "added": len(missing), "skin": skin_name}


def create_custom(cfg, name):
    name = str(name or "").strip()[:24]
    if not name:
        raise ThemeError("请输入自定义主题名称")
    cfg = _clone(cfg)
    cfg.setdefault("custom_themes", {})
    if _theme_name_reserved(cfg, name):
        raise ThemeError("已有同名主题")
    owner = cfg.get("settings", {}).get("active_theme_id")
    if owner not in themes.PRESET_THEMES and owner not in cfg["custom_themes"]:
        owner = next((k for k, v in themes.PRESET_THEMES.items() if v["skin"] == cfg["settings"].get("skin")), None)
    source = _owner_screens(cfg, owner) if owner else []
    if not source:
        source = [s for s in cfg.get("screens", []) if s.get("enabled", True) and s.get("kind") != "device_video"]
    if not source:
        raise ThemeError("当前没有可保存的主题屏幕")
    cid = "custom_" + str(int(time.time() * 1000))
    while cid in cfg["custom_themes"]:
        cid += "x"
    base_skin = cfg.get("settings", {}).get("skin") or next(iter(cfg["skins"]))
    new_skin = _unique_skin_name(cfg, name)
    cfg["skins"][new_skin] = copy.deepcopy(cfg["skins"].get(base_skin, next(iter(cfg["skins"].values()))))
    _select_owner(cfg, cid)  # cid 尚未有屏幕，这一步只停用其它有主题归属的屏幕
    clones = []
    for i, screen in enumerate(source):
        clone = copy.deepcopy(screen)
        clone.pop("theme_role", None)
        clone.update(theme_id=cid, preset_id=f"{cid}_{screen.get('preset_id') or i}", preset_version=1,
                     skin=new_skin, enabled=True)
        clones.append(clone)
    cfg["custom_themes"][cid] = {"name": name, "skin": new_skin, "created": int(time.time()),
                                    "description": f"自定义主题 · {len(clones)} 屏，可从其他主题继续复制屏幕。"}
    cfg["settings"]["skin"] = new_skin
    cfg["settings"]["active_theme_id"] = cid
    start = len(cfg["screens"])
    cfg["screens"].extend(clones)
    return {"config": cfg, "index": start, "id": cid}


def rename_custom(cfg, theme_id, name):
    name = str(name or "").strip()[:24]
    if not name:
        raise ThemeError("请输入自定义主题名称")
    cfg = _clone(cfg)
    meta = cfg.get("custom_themes", {}).get(theme_id)
    if not meta:
        raise ThemeError("未找到自定义主题", 404)
    if _theme_name_reserved(cfg, name, exclude=theme_id):
        raise ThemeError("已有同名主题")
    old_name, old_skin = str(meta.get("name") or ""), str(meta.get("skin") or "")
    if old_skin.startswith(old_name + " · 皮肤") and old_skin in cfg.get("skins", {}):
        old_data = cfg["skins"].pop(old_skin)
        new_skin = _unique_skin_name(cfg, name)
        cfg["skins"][new_skin] = old_data
        meta["skin"] = new_skin
        for screen in _owner_screens(cfg, theme_id):
            if screen.get("skin") == old_skin:
                screen["skin"] = new_skin
        if cfg.get("settings", {}).get("skin") == old_skin:
            cfg["settings"]["skin"] = new_skin
    meta["name"] = name
    return {"config": cfg, "index": _primary_index(cfg, theme_id), "id": theme_id}


def copy_screens(cfg, theme_id, indices):
    cfg = _clone(cfg)
    meta = cfg.get("custom_themes", {}).get(theme_id)
    if not meta:
        raise ThemeError("未找到自定义主题", 404)
    skin_name = meta.get("skin", "")
    if skin_name not in cfg.get("skins", {}):
        raise ThemeError("自定义主题的皮肤已丢失", 404)
    selected = []
    for raw in indices or []:
        try:
            index = int(raw)
        except (TypeError, ValueError):
            continue
        if 0 <= index < len(cfg.get("screens", [])) and index not in selected and cfg["screens"][index].get("theme_id") != theme_id:
            selected.append(index)
    if not selected:
        raise ThemeError("请选择至少一个其他主题或自建屏幕")
    active = cfg.get("settings", {}).get("active_theme_id") == theme_id
    existing_names = {s.get("name") for s in _owner_screens(cfg, theme_id)}
    stamp = int(time.time() * 1_000_000)
    clones = []
    for order, index in enumerate(selected):
        clone = copy.deepcopy(cfg["screens"][index])
        base_name = str(clone.get("name") or f"屏幕 {index + 1}")
        name, n = base_name, 2
        while name in existing_names:
            name = f"{base_name}（副本）" if n == 2 else f"{base_name}（副本 {n}）"
            n += 1
        existing_names.add(name)
        clone.pop("theme_role", None)
        clone.update(name=name, theme_id=theme_id, preset_id=f"{theme_id}_copy_{stamp}_{order}", preset_version=1,
                     skin=skin_name, enabled=active)
        clones.append(clone)
    start = len(cfg["screens"])
    cfg["screens"].extend(clones)
    count = len(_owner_screens(cfg, theme_id))
    meta["description"] = f"自定义主题 · {count} 屏，可从其他主题继续复制屏幕。"
    return {"config": cfg, "index": start, "added": len(clones), "id": theme_id}


def delete_custom(cfg, theme_id):
    cfg = _clone(cfg)
    meta = cfg.get("custom_themes", {}).pop(theme_id, None)
    if not meta:
        raise ThemeError("未找到自定义主题", 404)
    removed_presets = {s.get("preset_id") for s in _owner_screens(cfg, theme_id)}
    cfg["screens"] = [s for s in cfg.get("screens", []) if s.get("theme_id") != theme_id]
    cfg.get("settings", {}).get("theme_deleted", {}).pop(theme_id, None)
    for key in ("game_auto_screen", "netease_auto_screen"):
        if cfg.get("settings", {}).get(key) in removed_presets:
            cfg["settings"][key] = ""
    old_skin = meta.get("skin")
    if old_skin and old_skin not in themes.PRESET_THEME_SKINS and not any(
            other.get("skin") == old_skin for other in cfg.get("custom_themes", {}).values()):
        cfg.get("skins", {}).pop(old_skin, None)
    if cfg.get("settings", {}).get("active_theme_id") == theme_id:
        return apply(cfg, "apple")  # 统一走苹果主题的皮肤、屏幕重建与启用规则
    index = next((i for i, s in enumerate(cfg.get("screens", [])) if s.get("enabled", True)), 0)
    return {"config": cfg, "index": index}


def reset_builtin(cfg, theme_id):
    meta = themes.PRESET_THEMES.get(theme_id)
    pack = themes.pack(meta["skin"]) if meta else None
    if not meta or not pack:
        raise ThemeError("只有内置预设主题可以恢复默认设计", 404)
    cfg = _clone(cfg)
    skin_name = meta["skin"]
    cfg.setdefault("skins", {})[skin_name] = copy.deepcopy(pack["skin"])
    cfg["settings"]["skin"] = skin_name
    cfg["settings"]["active_theme_id"] = theme_id
    cfg.setdefault("settings", {}).get("theme_deleted", {}).pop(theme_id, None)
    kept = []
    for screen in cfg.get("screens", []):
        owner = screen.get("theme_id")
        if owner == theme_id:
            continue
        if owner in themes.PRESET_THEMES or owner in _custom_ids(cfg):
            screen["enabled"] = False
        elif screen.get("preset_id") in themes.PRESET_REVISIONS:
            screen["theme_id"], screen["enabled"] = "legacy", False
        kept.append(screen)
    cfg["screens"] = kept + preset_designs.build_theme(theme_id)
    return {"config": cfg, "index": len(kept), "reset": True}
