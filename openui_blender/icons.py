"""Safe Blender icon resolution across Blender 4.0+ versions."""

from __future__ import annotations

from typing import Set

_VALID_ICONS: Set[str] | None = None

# Friendly semantic icon aliases usable in OpenUI Lang components (e.g. icon="sparkles")
ICON_ALIASES: dict[str, tuple[str, ...]] = {
    "sparkles": ("SHADERFX", "SOLO_ON", "LIGHT_SUN"),
    "magic": ("SHADERFX", "MODIFIER"),
    "material": ("MATERIAL", "SHADING_RENDERED"),
    "shader": ("NODE_MATERIAL", "MATERIAL", "SHADING_RENDERED"),
    "light": ("LIGHT", "LIGHT_SUN", "OUTLINER_OB_LIGHT"),
    "sun": ("LIGHT_SUN", "LIGHT"),
    "camera": ("CAMERA_DATA", "OUTLINER_OB_CAMERA"),
    "cube": ("MESH_CUBE", "OUTLINER_OB_MESH"),
    "mesh": ("OUTLINER_OB_MESH", "MESH_CUBE"),
    "monkey": ("MESH_MONKEY", "OUTLINER_OB_MESH"),
    "sphere": ("MESH_UVSPHERE", "OUTLINER_OB_MESH"),
    "modifier": ("MODIFIER", "MODIFIER_ON"),
    "world": ("WORLD", "WORLD_DATA"),
    "scene": ("SCENE_DATA", "WORLD"),
    "play": ("PLAY", "TRIA_RIGHT"),
    "refresh": ("FILE_REFRESH", "LOOP_BACK"),
    "reset": ("LOOP_BACK", "FILE_REFRESH"),
    "check": ("CHECKMARK", "SOLO_ON"),
    "success": ("CHECKMARK", "INFO"),
    "info": ("INFO", "QUESTION"),
    "warning": ("ERROR", "INFO"),
    "error": ("CANCEL", "ERROR"),
    "danger": ("TRASH", "CANCEL", "ERROR"),
    "trash": ("TRASH", "X"),
    "settings": ("PREFERENCES", "TOOL_SETTINGS"),
    "sliders": ("PREFERENCES", "MODIFIER"),
    "code": ("CONSOLE", "TEXT"),
    "url": ("URL", "WORLD"),
    "render": ("RENDER_STILL", "SHADING_RENDERED"),
    "layers": ("RENDERLAYERS", "OUTLINER"),
    "chart": ("GRAPH", "RNDCURVE"),
    "table": ("SPREADSHEET", "LINENUMBERS_ON"),
}


def _load_valid_icons() -> Set[str]:
    global _VALID_ICONS
    if _VALID_ICONS is not None:
        return _VALID_ICONS
    try:
        import bpy  # type: ignore

        enum_items = (
            bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items
        )
        _VALID_ICONS = {item.identifier for item in enum_items}
    except Exception:
        _VALID_ICONS = {"NONE"}
    return _VALID_ICONS


def resolve_icon(icon_name: str | None, fallback: str = "NONE") -> str:
    """Resolve an OpenUI or Blender icon identifier safely without ever raising in draw()."""
    valid = _load_valid_icons()
    fb = fallback if fallback in valid else "NONE"
    if not icon_name or not isinstance(icon_name, str):
        return fb

    cleaned = icon_name.strip()
    if not cleaned:
        return fb

    upper = cleaned.upper().replace("-", "_").replace(" ", "_")
    if upper in valid:
        return upper

    lower = cleaned.lower().strip()
    if lower in ICON_ALIASES:
        for candidate in ICON_ALIASES[lower]:
            if candidate in valid:
                return candidate

    return fb
