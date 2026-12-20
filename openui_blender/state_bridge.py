"""Two-way reactive bridge between OpenUI Lang Store, Blender RNA properties, and 3D Scene."""

import json
from typing import Any, Callable, Dict, Optional

import bpy  # type: ignore

from .components import create_blender_library
from .lang import Library, RendererSession, is_binding, is_element_node
from .scene_ops import (
    CUSTOM_ACTION_HANDLERS,
    DEFAULT_TOOL_PROVIDER,
    apply_reactive_var_to_scene,
    hex_to_rgba,
    rgba_to_hex,
    sync_all_state_to_scene,
)

_SYNCING_SLOTS = False
_ACTIVE_SESSION: Optional[RendererSession] = None
_ACTIVE_LIBRARY: Optional[Library] = None
_LAST_RENDER_SNAPSHOT: Optional[Dict[str, Any]] = None
_FOLLOWUP_CALLBACK: Optional[Callable[[str, Any], None]] = None


def set_followup_callback(cb: Optional[Callable[[str, Any], None]]) -> None:
    global _FOLLOWUP_CALLBACK
    _FOLLOWUP_CALLBACK = cb


def _on_to_assistant(message: str, context_data: Any = None) -> None:
    if _FOLLOWUP_CALLBACK is not None:
        _FOLLOWUP_CALLBACK(message, context_data)


def get_active_library() -> Library:
    global _ACTIVE_LIBRARY
    if _ACTIVE_LIBRARY is None:
        _ACTIVE_LIBRARY = create_blender_library()
    return _ACTIVE_LIBRARY


def get_active_session() -> RendererSession:
    global _ACTIVE_SESSION
    if _ACTIVE_SESSION is None:
        lib = get_active_library()
        _ACTIVE_SESSION = RendererSession(
            library=lib,
            tool_provider=dict(DEFAULT_TOOL_PROVIDER),
            custom_actions=dict(CUSTOM_ACTION_HANDLERS),
            on_to_assistant=_on_to_assistant,
        )
    return _ACTIVE_SESSION


def reset_active_session() -> RendererSession:
    global _ACTIVE_SESSION, _LAST_RENDER_SNAPSHOT
    lib = get_active_library()
    _ACTIVE_SESSION = RendererSession(
        library=lib,
        tool_provider=dict(DEFAULT_TOOL_PROVIDER),
        custom_actions=dict(CUSTOM_ACTION_HANDLERS),
        on_to_assistant=_on_to_assistant,
    )
    _LAST_RENDER_SNAPSHOT = None
    return _ACTIVE_SESSION


def get_last_snapshot() -> Optional[Dict[str, Any]]:
    return _LAST_RENDER_SNAPSHOT


def update_session_source(source_text: str, is_streaming: bool = False, scene=None) -> Dict[str, Any]:
    """Feed full OpenUI Lang source text into the active session and sync slots + 3D scene."""
    global _LAST_RENDER_SNAPSHOT
    session = get_active_session()
    snap = session.update(source_text, is_streaming=is_streaming)
    _LAST_RENDER_SNAPSHOT = snap

    target_scene = scene or getattr(bpy.context, "scene", None)
    if target_scene is not None:
        sync_session_to_blender_slots(target_scene, session, snap.get("root"))
    sync_all_state_to_scene(session.store.snapshot())
    tag_redraw_all_views()
    return snap


def patch_session_source(patch_text: str, is_streaming: bool = False, scene=None) -> Dict[str, Any]:
    """Apply an incremental OpenUI Lang patch (mergeStatements) and sync slots + 3D scene."""
    global _LAST_RENDER_SNAPSHOT
    session = get_active_session()
    snap = session.apply_patch(patch_text, is_streaming=is_streaming)
    _LAST_RENDER_SNAPSHOT = snap

    target_scene = scene or getattr(bpy.context, "scene", None)
    if target_scene is not None:
        sync_session_to_blender_slots(target_scene, session, snap.get("root"))
    sync_all_state_to_scene(session.store.snapshot())
    tag_redraw_all_views()
    return snap


def refresh_evaluated_tree(scene=None) -> Optional[Dict[str, Any]]:
    """Re-evaluate the current program after a reactive $state change."""
    global _LAST_RENDER_SNAPSHOT
    session = get_active_session()
    if not session.source_text:
        return _LAST_RENDER_SNAPSHOT
    snap = session.update(session.source_text, is_streaming=False)
    _LAST_RENDER_SNAPSHOT = snap
    target_scene = scene or getattr(bpy.context, "scene", None)
    if target_scene is not None:
        sync_session_to_blender_slots(target_scene, session, snap.get("root"))
    tag_redraw_all_views()
    return snap


def tag_redraw_all_views() -> None:
    wm = getattr(bpy.context, "window_manager", None)
    if not wm:
        return
    for win in wm.windows:
        for area in win.screen.areas:
            if area.type in ("VIEW_3D", "PROPERTIES"):
                area.tag_redraw()


# ─────────────────────────────────────────────────────────────────────────────
# Slot Update Callbacks (Blender Native Widget -> OpenUI Store -> 3D Scene)
# ─────────────────────────────────────────────────────────────────────────────


def _push_slot_change(slot, new_value: Any) -> None:
    global _SYNCING_SLOTS, _LAST_RENDER_SNAPSHOT
    if _SYNCING_SLOTS or not slot.key:
        return
    _SYNCING_SLOTS = True
    try:
        session = get_active_session()
        session.store.set(slot.key, new_value)
        apply_reactive_var_to_scene(slot.key, new_value)
        if session.source_text:
            _LAST_RENDER_SNAPSHOT = session.update(session.source_text, is_streaming=False)
        tag_redraw_all_views()
    finally:
        _SYNCING_SLOTS = False


def _on_f01_update(self, _context):
    _push_slot_change(self, round(float(self.f_0_1), 4))


def _on_f10_update(self, _context):
    v = max(self.min_val, min(self.max_val, float(self.f_0_10)))
    _push_slot_change(self, round(v, 4))


def _on_f100_update(self, _context):
    v = max(self.min_val, min(self.max_val, float(self.f_0_100)))
    _push_slot_change(self, round(v, 3))


def _on_f360_update(self, _context):
    v = max(self.min_val, min(self.max_val, float(self.f_deg)))
    _push_slot_change(self, round(v, 2))


def _on_ffov_update(self, _context):
    v = max(self.min_val, min(self.max_val, float(self.f_fov)))
    _push_slot_change(self, round(v, 2))


def _on_fany_update(self, _context):
    v = float(self.float_any)
    if self.max_val > self.min_val:
        v = max(self.min_val, min(self.max_val, v))
    _push_slot_change(self, round(v, 4))


def _on_i06_update(self, _context):
    _push_slot_change(self, int(self.i_0_6))


def _on_i24_update(self, _context):
    _push_slot_change(self, int(self.i_1_24))


def _on_bool_update(self, _context):
    _push_slot_change(self, bool(self.bool_val))


def _on_str_update(self, _context):
    _push_slot_change(self, str(self.str_val))


def _on_color_update(self, _context):
    _push_slot_change(self, rgba_to_hex(self.color_val))


def _on_vec3_update(self, _context):
    _push_slot_change(self, [round(float(self.vec3_val[0]), 3), round(float(self.vec3_val[1]), 3), round(float(self.vec3_val[2]), 3)])


class OpenUIStateSlot(bpy.types.PropertyGroup):
    """Dynamic RNA slot backing a single OpenUI Lang $variable for native UI widgets."""

    key: bpy.props.StringProperty(name="Variable Key", default="")
    min_val: bpy.props.FloatProperty(name="Min", default=0.0)
    max_val: bpy.props.FloatProperty(name="Max", default=1.0)

    f_0_1: bpy.props.FloatProperty(name="Factor", min=0.0, max=1.0, subtype="FACTOR", update=_on_f01_update)
    f_0_10: bpy.props.FloatProperty(name="Value", min=0.0, max=10.0, update=_on_f10_update)
    f_0_100: bpy.props.FloatProperty(name="Value", min=0.0, max=100.0, update=_on_f100_update)
    f_deg: bpy.props.FloatProperty(name="Angle", min=-180.0, max=360.0, update=_on_f360_update)
    f_fov: bpy.props.FloatProperty(name="Lens", min=15.0, max=150.0, update=_on_ffov_update)
    float_any: bpy.props.FloatProperty(name="Value", soft_min=-100.0, soft_max=100.0, update=_on_fany_update)

    i_0_6: bpy.props.IntProperty(name="Levels", min=0, max=6, update=_on_i06_update)
    i_1_24: bpy.props.IntProperty(name="Count", min=1, max=24, update=_on_i24_update)

    bool_val: bpy.props.BoolProperty(name="Toggle", default=False, update=_on_bool_update)
    str_val: bpy.props.StringProperty(name="Text", default="", update=_on_str_update)
    color_val: bpy.props.FloatVectorProperty(
        name="Color",
        subtype="COLOR",
        size=4,
        min=0.0,
        max=1.0,
        default=(0.0, 0.75, 1.0, 1.0),
        update=_on_color_update,
    )
    vec3_val: bpy.props.FloatVectorProperty(
        name="Vector",
        subtype="XYZ",
        size=3,
        default=(0.0, 0.0, 0.0),
        update=_on_vec3_update,
    )


class OpenUIUIStateItem(bpy.types.PropertyGroup):
    """Stores UI-local state like collapsed cards and active tabs without polluting $store."""

    item_id: bpy.props.StringProperty(default="")
    collapsed: bpy.props.BoolProperty(default=False)
    active_tab: bpy.props.StringProperty(default="")


def _collect_bindings_and_ranges(node: Any, out: Dict[str, Dict[str, Any]]) -> None:
    """Walk an evaluated ElementNode tree to discover $bindings and their min/max hints."""
    if not is_element_node(node):
        if isinstance(node, list):
            for item in node:
                _collect_bindings_and_ranges(item, out)
        return

    tname = node.get("typeName", "")
    props = node.get("props") or {}
    for pname, pval in props.items():
        if is_binding(pval):
            bname = pval["$binding"]
            info = out.setdefault(bname, {})
            if tname == "Slider":
                info["min"] = float(props.get("min", 0.0) if props.get("min") is not None else 0.0)
                info["max"] = float(props.get("max", 1.0) if props.get("max") is not None else 1.0)
                info["step"] = float(props.get("step", 0.01) if props.get("step") is not None else 0.01)
            elif tname == "ColorPicker":
                info["kind"] = "color"
            elif tname == "Toggle":
                info["kind"] = "bool"
            elif tname == "Vector3":
                info["kind"] = "vec3"
            elif tname in ("Input", "Select", "Tabs"):
                info["kind"] = "str"
        elif is_element_node(pval) or isinstance(pval, list):
            _collect_bindings_and_ranges(pval, out)


def sync_session_to_blender_slots(scene, session: RendererSession, root_node: Any = None) -> None:
    """Synchronize all $variables in session.store into scene.openui_slots outside draw()."""
    global _SYNCING_SLOTS
    if scene is None or not hasattr(scene, "openui_slots"):
        return

    hints: Dict[str, Dict[str, Any]] = {}
    if root_node is not None:
        _collect_bindings_and_ranges(root_node, hints)

    snap = session.store.snapshot()
    all_keys = list(snap.keys())
    for bkey in hints:
        if bkey not in snap:
            all_keys.append(bkey)

    _SYNCING_SLOTS = True
    try:
        existing_map = {slot.key: slot for slot in scene.openui_slots}
        for key in all_keys:
            slot = existing_map.get(key)
            if slot is None:
                slot = scene.openui_slots.add()
                slot.key = key
                existing_map[key] = slot

            val = snap.get(key)
            meta = hints.get(key, {})
            lo = float(meta.get("min", 0.0))
            hi = float(meta.get("max", 1.0))
            slot.min_val = lo
            slot.max_val = hi

            if isinstance(val, bool) or meta.get("kind") == "bool":
                slot.bool_val = bool(val) if val is not None else False
            elif isinstance(val, (int, float)):
                fval = float(val)
                slot.f_0_1 = max(0.0, min(1.0, fval))
                slot.f_0_10 = max(0.0, min(10.0, fval))
                slot.f_0_100 = max(0.0, min(100.0, fval))
                slot.f_deg = max(-180.0, min(360.0, fval))
                slot.f_fov = max(15.0, min(150.0, fval))
                slot.float_any = fval
                slot.i_0_6 = max(0, min(6, int(round(fval))))
                slot.i_1_24 = max(1, min(24, int(round(fval))))
            elif isinstance(val, str):
                slot.str_val = val
                if val.startswith("#") or meta.get("kind") == "color":
                    slot.color_val = hex_to_rgba(val, 1.0)
            elif isinstance(val, (list, tuple)) and len(val) >= 3:
                try:
                    slot.vec3_val = (float(val[0]), float(val[1]), float(val[2]))
                except (TypeError, ValueError):
                    pass
    finally:
        _SYNCING_SLOTS = False


def find_slot(scene, var_name: str):
    if scene is None or not hasattr(scene, "openui_slots"):
        return None
    key = var_name if var_name.startswith("$") else f"${var_name}"
    for slot in scene.openui_slots:
        if slot.key == key:
            return slot
    return None


def select_slider_prop_name(min_v: float, max_v: float, step_v: float) -> str:
    """Choose the best-fitting RNA slider property on OpenUIStateSlot for crisp proportional bars."""
    is_integer_step = step_v >= 1.0 and abs(step_v - round(step_v)) < 1e-6
    if is_integer_step and min_v >= 0.0 and max_v <= 6.0:
        return "i_0_6"
    if is_integer_step and min_v >= 1.0 and max_v <= 24.0:
        return "i_1_24"
    if min_v >= 0.0 and max_v <= 1.0:
        return "f_0_1"
    if min_v >= 0.0 and max_v <= 10.0:
        return "f_0_10"
    if min_v >= 15.0 and max_v <= 150.0:
        return "f_fov"
    if min_v >= 0.0 and max_v <= 100.0:
        return "f_0_100"
    if min_v >= -180.0 and max_v <= 360.0:
        return "f_deg"
    return "float_any"


def encode_action_payload(action_val: Any) -> str:
    if action_val is None:
        return ""
    try:
        return json.dumps(action_val, ensure_ascii=False)
    except Exception:
        return ""
