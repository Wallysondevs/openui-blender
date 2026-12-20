"""Live 3D Blender scene operations, smart reactive $state bindings, and tool providers."""

from __future__ import annotations

import json
import math
import os
import urllib.error
import urllib.request
from typing import Any, Dict, Tuple


def hex_to_rgba(value: Any, alpha: float = 1.0) -> Tuple[float, float, float, float]:
    """Parse '#rrggbb' or [r, g, b] into linear-ish Blender RGBA floats in [0..1]."""
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        try:
            r, g, b = float(value[0]), float(value[1]), float(value[2])
            if max(r, g, b) > 1.0:
                r, g, b = r / 255.0, g / 255.0, b / 255.0
            a = float(value[3]) if len(value) >= 4 else alpha
            return (max(0.0, min(1.0, r)), max(0.0, min(1.0, g)), max(0.0, min(1.0, b)), a)
        except (TypeError, ValueError):
            return (0.8, 0.8, 0.8, alpha)

    if isinstance(value, str):
        s = value.strip().lstrip("#")
        if len(s) == 3:
            s = "".join(ch * 2 for ch in s)
        if len(s) >= 6:
            try:
                sr = int(s[0:2], 16) / 255.0
                sg = int(s[2:4], 16) / 255.0
                sb = int(s[4:6], 16) / 255.0
                # Convert sRGB to Blender linear color space for accurate viewport shaders
                def _srgb_to_lin(c: float) -> float:
                    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

                return (_srgb_to_lin(sr), _srgb_to_lin(sg), _srgb_to_lin(sb), alpha)
            except ValueError:
                pass
    return (0.0, 0.75, 1.0, alpha)


def rgba_to_hex(rgba: Any) -> str:
    """Convert linear Blender RGBA floats back into #rrggbb sRGB hex."""
    try:
        r, g, b = float(rgba[0]), float(rgba[1]), float(rgba[2])
    except Exception:
        return "#00e5ff"

    def _lin_to_srgb(c: float) -> int:
        c = max(0.0, min(1.0, c))
        s = c * 12.92 if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055
        return max(0, min(255, int(round(s * 255.0))))

    return f"#{_lin_to_srgb(r):02x}{_lin_to_srgb(g):02x}{_lin_to_srgb(b):02x}"


# Explicit bindings registered by @BindSceneProp: {"$var": ("HeroMesh", "roughness")}
EXPLICIT_SCENE_BINDINGS: Dict[str, Tuple[str, str]] = {}


def _get_hero_mesh():
    """Find the primary target mesh in the scene (HeroMesh, active mesh, or first mesh)."""
    import bpy  # type: ignore

    if "HeroMesh" in bpy.data.objects and bpy.data.objects["HeroMesh"].type == "MESH":
        return bpy.data.objects["HeroMesh"]
    ctx_obj = getattr(bpy.context, "active_object", None)
    if ctx_obj is not None and ctx_obj.type == "MESH":
        return ctx_obj
    for obj in bpy.data.objects:
        if obj.type == "MESH" and not obj.name.startswith("StudioGround"):
            return obj
    return None


def _ensure_principled_material(obj, mat_name: str = "OpenUI_HeroMaterial"):
    """Ensure the mesh has a node-based Principled BSDF material and return (material, bsdf_node)."""
    import bpy  # type: ignore

    if obj is None or obj.type != "MESH":
        return None, None

    mat = obj.active_material
    if mat is None or not mat.use_nodes:
        mat = bpy.data.materials.get(mat_name) or bpy.data.materials.new(name=mat_name)
        mat.use_nodes = True
        if len(obj.data.materials) == 0:
            obj.data.materials.append(mat)
        else:
            obj.data.materials[0] = mat

    bsdf = None
    for node in mat.node_tree.nodes:
        if node.type == "BSDF_PRINCIPLED":
            bsdf = node
            break
    if bsdf is None:
        bsdf = mat.node_tree.nodes.new("ShaderNodeBsdfPrincipled")
    return mat, bsdf


def _set_bsdf_input(bsdf, names: Tuple[str, ...], value: Any) -> bool:
    """Set a Principled BSDF socket across Blender 4.0+ socket naming conventions."""
    if bsdf is None:
        return False
    for socket_name in names:
        sock = bsdf.inputs.get(socket_name)
        if sock is not None:
            try:
                sock.default_value = value
                return True
            except Exception:
                pass
    return False


def apply_reactive_var_to_scene(var_name: str, value: Any) -> None:
    """Live-sync an OpenUI $state variable directly into Blender 3D objects, shaders, lights & modifiers."""
    if value is None:
        return
    try:
        import bpy  # type: ignore
    except Exception:
        return

    clean_key = var_name.lstrip("$").lower()

    # Check explicit binding if registered
    target_obj_name = "active"
    if var_name in EXPLICIT_SCENE_BINDINGS:
        target_obj_name, clean_key = EXPLICIT_SCENE_BINDINGS[var_name]
        clean_key = clean_key.lower()

    obj = (
        bpy.data.objects.get(target_obj_name)
        if target_obj_name not in ("active", "", "world")
        else _get_hero_mesh()
    )

    # 1. Material / Shader reactive properties
    if clean_key in (
        "base_color",
        "color",
        "primary_color",
        "albedo",
        "metallic",
        "roughness",
        "emission_color",
        "emission_strength",
        "emission",
        "coat",
        "clearcoat",
        "ior",
        "transmission",
    ):
        if obj is not None:
            _, bsdf = _ensure_principled_material(obj)
            if clean_key in ("base_color", "color", "primary_color", "albedo"):
                rgba = hex_to_rgba(value, 1.0)
                _set_bsdf_input(bsdf, ("Base Color",), rgba)
                obj.color = rgba
            elif clean_key == "metallic":
                _set_bsdf_input(bsdf, ("Metallic",), max(0.0, min(1.0, float(value))))
            elif clean_key == "roughness":
                _set_bsdf_input(bsdf, ("Roughness",), max(0.0, min(1.0, float(value))))
            elif clean_key == "emission_color":
                _set_bsdf_input(bsdf, ("Emission Color", "Emission"), hex_to_rgba(value, 1.0))
            elif clean_key in ("emission_strength", "emission"):
                _set_bsdf_input(bsdf, ("Emission Strength",), max(0.0, float(value)))
            elif clean_key in ("coat", "clearcoat"):
                _set_bsdf_input(bsdf, ("Coat Weight", "Clearcoat"), max(0.0, min(1.0, float(value))))
            elif clean_key == "ior":
                _set_bsdf_input(bsdf, ("IOR",), max(1.0, float(value)))
            elif clean_key == "transmission":
                _set_bsdf_input(bsdf, ("Transmission Weight", "Transmission"), max(0.0, min(1.0, float(value))))

    # 2. Transform reactive properties
    elif clean_key in ("scale", "uniform_scale") and obj is not None:
        s = max(0.05, float(value))
        obj.scale = (s, s, s)
    elif clean_key == "scale_vec" and obj is not None and isinstance(value, (list, tuple)) and len(value) >= 3:
        obj.scale = (float(value[0]), float(value[1]), float(value[2]))
    elif clean_key in ("location", "position") and obj is not None and isinstance(value, (list, tuple)) and len(value) >= 3:
        obj.location = (float(value[0]), float(value[1]), float(value[2]))
    elif clean_key in ("rotation_z", "turntable", "yaw") and obj is not None:
        obj.rotation_euler[2] = math.radians(float(value))
    elif clean_key in ("rotation_x", "pitch") and obj is not None:
        obj.rotation_euler[0] = math.radians(float(value))
    elif clean_key in ("rotation_y", "roll") and obj is not None:
        obj.rotation_euler[1] = math.radians(float(value))

    # 3. Non-destructive geometry modifiers
    elif clean_key in ("subdiv", "subdiv_levels", "subdivision") and obj is not None:
        lvl = max(0, min(4, int(round(float(value)))))
        mod = obj.modifiers.get("OpenUI_Subsurf")
        if lvl == 0 and mod is not None:
            obj.modifiers.remove(mod)
        elif lvl > 0:
            if mod is None:
                mod = obj.modifiers.new(name="OpenUI_Subsurf", type="SUBSURF")
            mod.levels = lvl
            mod.render_levels = lvl
    elif clean_key in ("bevel", "bevel_width") and obj is not None:
        w = max(0.0, float(value))
        mod = obj.modifiers.get("OpenUI_Bevel")
        if w <= 0.0001 and mod is not None:
            obj.modifiers.remove(mod)
        elif w > 0.0001:
            if mod is None:
                mod = obj.modifiers.new(name="OpenUI_Bevel", type="BEVEL")
                mod.segments = 3
            mod.width = w
    elif clean_key in ("wireframe", "show_wireframe") and obj is not None:
        flag = bool(value)
        obj.show_wire = flag
        obj.show_all_edges = flag
    elif clean_key in ("array_count", "clones") and obj is not None:
        cnt = max(1, min(16, int(round(float(value)))))
        mod = obj.modifiers.get("OpenUI_Array")
        if cnt <= 1 and mod is not None:
            obj.modifiers.remove(mod)
        elif cnt > 1:
            if mod is None:
                mod = obj.modifiers.new(name="OpenUI_Array", type="ARRAY")
                mod.relative_offset_displace = (1.35, 0.0, 0.0)
            mod.count = cnt
    elif clean_key in ("twist", "twist_angle") and obj is not None:
        ang = float(value)
        mod = obj.modifiers.get("OpenUI_Twist")
        if abs(ang) < 0.5 and mod is not None:
            obj.modifiers.remove(mod)
        elif abs(ang) >= 0.5:
            if mod is None:
                mod = obj.modifiers.new(name="OpenUI_Twist", type="SIMPLE_DEFORM")
                mod.deform_method = "TWIST"
                mod.deform_axis = "Z"
            mod.angle = math.radians(ang)

    # 4. Studio Lights, World & Camera
    elif clean_key in ("sun_energy", "key_light", "light_energy"):
        key_light = bpy.data.objects.get("Studio_KeyLight")
        if key_light and key_light.type == "LIGHT":
            key_light.data.energy = max(0.0, float(value) * 40.0 if float(value) <= 20 else float(value))
        else:
            for o in bpy.data.objects:
                if o.type == "LIGHT":
                    o.data.energy = max(0.0, float(value) * 30.0 if float(value) <= 20 else float(value))
                    break
    elif clean_key in ("rim_energy", "rim_light"):
        rim = bpy.data.objects.get("Studio_RimLight")
        if rim and rim.type == "LIGHT":
            rim.data.energy = max(0.0, float(value) * 35.0 if float(value) <= 20 else float(value))
    elif clean_key in ("rim_color", "light_color"):
        rim = bpy.data.objects.get("Studio_RimLight")
        if rim and rim.type == "LIGHT":
            rgba = hex_to_rgba(value)
            rim.data.color = (rgba[0], rgba[1], rgba[2])
    elif clean_key in ("world_strength", "ambient", "env_strength"):
        world = bpy.context.scene.world
        if world and world.use_nodes:
            bg = world.node_tree.nodes.get("Background")
            if bg:
                bg.inputs[1].default_value = max(0.0, float(value))
    elif clean_key in ("cam_fov", "focal_length"):
        cam = bpy.context.scene.camera
        if cam and cam.type == "CAMERA":
            cam.data.lens = max(15.0, min(150.0, float(value)))
    elif clean_key == "primitive_kind" and isinstance(value, str):
        action_spawn_primitive(kind=value)
    elif clean_key == "lighting_preset" and isinstance(value, str):
        action_setup_studio_rig(preset=value)


def sync_all_state_to_scene(state_snapshot: Dict[str, Any]) -> None:
    """Apply an entire OpenUI store snapshot onto the Blender 3D scene."""
    # Ensure primitive_kind / lighting_preset run first if present
    priority_keys = ["$primitive_kind", "$lighting_preset"]
    for pk in priority_keys:
        if pk in state_snapshot and state_snapshot[pk] is not None:
            apply_reactive_var_to_scene(pk, state_snapshot[pk])
    for key, val in state_snapshot.items():
        if key not in priority_keys:
            apply_reactive_var_to_scene(key, val)


# ─────────────────────────────────────────────────────────────────────────────
# Custom @Action Handlers
# ─────────────────────────────────────────────────────────────────────────────


def action_spawn_primitive(kind: str = "monkey", name: str = "HeroMesh", color: str = "#00e5ff", **_kw) -> Dict[str, Any]:
    """Spawn or replace the hero 3D primitive cleanly without breaking modifiers/materials."""
    import bpy  # type: ignore

    kind_l = str(kind or "monkey").lower().strip()
    target_name = str(name or "HeroMesh").strip() or "HeroMesh"

    # Preserve existing material if replacing HeroMesh
    existing = bpy.data.objects.get(target_name)
    prev_mat = existing.active_material if (existing and existing.type == "MESH") else None
    prev_loc = tuple(existing.location) if existing else (0.0, 0.0, 0.9)
    prev_rot = tuple(existing.rotation_euler) if existing else (0.0, 0.0, math.radians(22.0))
    prev_scale = tuple(existing.scale) if existing else (1.0, 1.0, 1.0)

    # Also remove default startup Cube if untouched and we're creating HeroMesh
    if target_name == "HeroMesh" and "Cube" in bpy.data.objects and existing is None:
        cube = bpy.data.objects["Cube"]
        bpy.data.objects.remove(cube, do_unlink=True)

    if existing is not None:
        bpy.data.objects.remove(existing, do_unlink=True)

    if kind_l in ("monkey", "suzanne"):
        bpy.ops.mesh.primitive_monkey_add(size=1.8, location=prev_loc)
    elif kind_l == "torus":
        bpy.ops.mesh.primitive_torus_add(major_radius=1.05, minor_radius=0.36, major_segments=48, minor_segments=24, location=prev_loc)
    elif kind_l in ("sphere", "uvsphere"):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=1.0, location=prev_loc)
    elif kind_l in ("icosphere", "crystal"):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2 if kind_l == "crystal" else 3, radius=1.05, location=prev_loc)
    elif kind_l == "cylinder":
        bpy.ops.mesh.primitive_cylinder_add(vertices=36, radius=0.85, depth=1.8, location=prev_loc)
    else:
        bpy.ops.mesh.primitive_cube_add(size=1.6, location=prev_loc)

    obj = bpy.context.active_object
    if obj is not None:
        obj.name = target_name
        obj.rotation_euler = prev_rot
        obj.scale = prev_scale
        if kind_l != "crystal":
            for poly in obj.data.polygons:
                poly.use_smooth = True
        if prev_mat is not None:
            if len(obj.data.materials) == 0:
                obj.data.materials.append(prev_mat)
            else:
                obj.data.materials[0] = prev_mat
        else:
            _, bsdf = _ensure_principled_material(obj)
            rgba = hex_to_rgba(color, 1.0)
            _set_bsdf_input(bsdf, ("Base Color",), rgba)
            _set_bsdf_input(bsdf, ("Metallic",), 0.75)
            _set_bsdf_input(bsdf, ("Roughness",), 0.22)
            obj.color = rgba

    _ensure_studio_backdrop()
    return {"spawned": target_name, "kind": kind_l}


def _ensure_studio_backdrop() -> None:
    """Create a subtle dark studio ground plane if none exists so shadows & reflections pop."""
    import bpy  # type: ignore

    if "StudioGround" in bpy.data.objects:
        return
    prev_active = bpy.context.view_layer.objects.active
    bpy.ops.mesh.primitive_plane_add(size=18.0, location=(0.0, 0.0, -0.15))
    ground = bpy.context.active_object
    if ground:
        ground.name = "StudioGround"
        mat = bpy.data.materials.get("OpenUI_GroundMat") or bpy.data.materials.new("OpenUI_GroundMat")
        mat.use_nodes = True
        bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf:
            _set_bsdf_input(bsdf, ("Base Color",), (0.025, 0.028, 0.038, 1.0))
            _set_bsdf_input(bsdf, ("Metallic",), 0.35)
            _set_bsdf_input(bsdf, ("Roughness",), 0.28)
        ground.data.materials.append(mat)
    if prev_active and prev_active.name in bpy.data.objects:
        bpy.context.view_layer.objects.active = prev_active


def action_setup_studio_rig(preset: str = "cyberpunk", **_kw) -> Dict[str, Any]:
    """Configure 3-point area lighting, world sky, camera framing, and viewport shading."""
    import bpy  # type: ignore

    p = str(preset or "cyberpunk").lower().strip()
    palettes = {
        "cyberpunk": {
            "key": ((3.2, -3.4, 3.8), (0.0, 0.92, 1.0), 220.0),
            "rim": ((-3.4, 2.8, 2.8), (1.0, 0.12, 0.58), 280.0),
            "fill": ((0.0, -4.2, 1.8), (0.35, 0.45, 1.0), 80.0),
            "bg": (0.012, 0.015, 0.03, 1.0),
            "bg_str": 0.7,
        },
        "warm_product": {
            "key": ((3.5, -3.0, 4.2), (1.0, 0.78, 0.55), 260.0),
            "rim": ((-3.2, 2.6, 3.0), (0.45, 0.72, 1.0), 180.0),
            "fill": ((-1.5, -3.8, 2.0), (1.0, 0.92, 0.85), 95.0),
            "bg": (0.03, 0.024, 0.02, 1.0),
            "bg_str": 0.8,
        },
        "dramatic_rim": {
            "key": ((2.4, -3.6, 3.5), (0.95, 0.97, 1.0), 140.0),
            "rim": ((-2.8, 3.2, 3.2), (1.0, 0.32, 0.08), 360.0),
            "fill": ((2.0, 2.0, 1.4), (0.15, 0.3, 0.7), 50.0),
            "bg": (0.008, 0.008, 0.012, 1.0),
            "bg_str": 0.4,
        },
        "clean_studio": {
            "key": ((3.4, -3.2, 4.4), (1.0, 0.98, 0.96), 240.0),
            "rim": ((-3.4, 2.8, 3.4), (0.85, 0.92, 1.0), 190.0),
            "fill": ((0.0, -4.5, 2.2), (0.95, 0.97, 1.0), 110.0),
            "bg": (0.045, 0.05, 0.06, 1.0),
            "bg_str": 1.0,
        },
    }
    cfg = palettes.get(p, palettes["cyberpunk"])

    def _upsert_area_light(lname: str, loc: Tuple[float, float, float], col: Tuple[float, float, float], energy: float):
        obj = bpy.data.objects.get(lname)
        if obj is None or obj.type != "LIGHT":
            ldata = bpy.data.lights.new(name=lname, type="AREA")
            ldata.size = 2.5
            obj = bpy.data.objects.new(name=lname, object_data=ldata)
            bpy.context.scene.collection.objects.link(obj)
        obj.location = loc
        obj.data.color = col
        obj.data.energy = energy
        # Aim toward (0, 0, 0.8)
        dx, dy, dz = -loc[0], -loc[1], 0.8 - loc[2]
        dist_xy = math.hypot(dx, dy)
        obj.rotation_euler = (math.atan2(dist_xy, -dz), 0.0, math.atan2(dy, dx) - math.pi / 2.0)

    # Remove default point "Light" if present
    if "Light" in bpy.data.objects:
        bpy.data.objects.remove(bpy.data.objects["Light"], do_unlink=True)

    _upsert_area_light("Studio_KeyLight", *cfg["key"])
    _upsert_area_light("Studio_RimLight", *cfg["rim"])
    _upsert_area_light("Studio_FillLight", *cfg["fill"])
    _ensure_studio_backdrop()

    # World background
    scene = bpy.context.scene
    if scene.world is None:
        scene.world = bpy.data.worlds.new("StudioWorld")
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = cfg["bg"]
        bg.inputs[1].default_value = cfg["bg_str"]

    # Frame camera nicely
    cam = scene.camera
    if cam is None:
        cdata = bpy.data.cameras.new("StudioCam")
        cam = bpy.data.objects.new("StudioCam", cdata)
        scene.collection.objects.link(cam)
        scene.camera = cam
    cam.location = (3.6, -4.1, 2.55)
    cam.rotation_euler = (math.radians(68.0), 0.0, math.radians(41.0))
    cam.data.lens = 50.0

    action_frame_viewport(shading="RENDERED")
    return {"preset": p, "lights": 3}


def action_apply_material(
    target: str = "active",
    base_color: str = "#00e5ff",
    metallic: float = 0.7,
    roughness: float = 0.2,
    emission_strength: float = 0.0,
    **_kw,
) -> Dict[str, Any]:
    import bpy  # type: ignore

    obj = _get_hero_mesh() if target in ("active", "") else bpy.data.objects.get(target)
    if obj is None:
        return {"ok": False, "reason": "no_mesh"}
    _, bsdf = _ensure_principled_material(obj)
    rgba = hex_to_rgba(base_color, 1.0)
    _set_bsdf_input(bsdf, ("Base Color",), rgba)
    _set_bsdf_input(bsdf, ("Metallic",), float(metallic))
    _set_bsdf_input(bsdf, ("Roughness",), float(roughness))
    _set_bsdf_input(bsdf, ("Emission Color", "Emission"), rgba)
    _set_bsdf_input(bsdf, ("Emission Strength",), float(emission_strength))
    obj.color = rgba
    return {"ok": True, "object": obj.name}


def action_add_modifier(target: str = "active", mod_type: str = "SUBSURF", value: float = 2.0, **_kw) -> Dict[str, Any]:
    import bpy  # type: ignore

    obj = _get_hero_mesh() if target in ("active", "") else bpy.data.objects.get(target)
    if obj is None or obj.type != "MESH":
        return {"ok": False}
    mt = str(mod_type or "SUBSURF").upper().strip()
    if mt == "SUBSURF":
        apply_reactive_var_to_scene("$subdiv", value)
    elif mt == "BEVEL":
        apply_reactive_var_to_scene("$bevel_width", value)
    elif mt == "ARRAY":
        apply_reactive_var_to_scene("$array_count", value)
    elif mt == "WIREFRAME":
        apply_reactive_var_to_scene("$wireframe", bool(value))
    elif mt == "SIMPLE_DEFORM":
        apply_reactive_var_to_scene("$twist", value)
    return {"ok": True, "modifier": mt}


def action_bind_scene_prop(state_var: str = "", target: str = "active", property_name: str = "", **_kw) -> Dict[str, Any]:
    key = state_var if state_var.startswith("$") else f"${state_var}"
    EXPLICIT_SCENE_BINDINGS[key] = (target, property_name)
    return {"bound": key, "target": target, "property": property_name}


def action_frame_viewport(shading: str = "RENDERED", **_kw) -> Dict[str, Any]:
    """Configure 3D viewport shading, open N-panel sidebar, and frame camera/scene nicely."""
    import bpy  # type: ignore

    mode = str(shading or "RENDERED").upper().strip()
    if mode not in ("WIREFRAME", "SOLID", "MATERIAL", "RENDERED"):
        mode = "RENDERED"

    wm = bpy.context.window_manager
    if wm:
        for win in wm.windows:
            for area in win.screen.areas:
                if area.type == "VIEW_3D":
                    for space in area.spaces:
                        if space.type == "VIEW_3D":
                            space.show_region_ui = True
                            space.shading.type = mode
                            if mode == "SOLID":
                                space.shading.color_type = "OBJECT"
                                space.shading.light = "STUDIO"
                                space.shading.show_specular_highlight = True
                            if hasattr(space, "region_3d") and space.region_3d is not None:
                                space.region_3d.view_perspective = "CAMERA" if bpy.context.scene.camera else "PERSP"
                    area.tag_redraw()
    return {"shading": mode}


CUSTOM_ACTION_HANDLERS = {
    "SpawnPrimitive": action_spawn_primitive,
    "SetupStudioRig": action_setup_studio_rig,
    "ApplyMaterial": action_apply_material,
    "AddModifier": action_add_modifier,
    "BindSceneProp": action_bind_scene_prop,
    "FrameViewport": action_frame_viewport,
}


# ─────────────────────────────────────────────────────────────────────────────
# Built-in Query / Mutation Tool Providers (+ Optional Monid Tool Router)
# ─────────────────────────────────────────────────────────────────────────────


def tool_scene_inspector(args: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """Live Query tool: returns structured telemetry of all objects, polycounts, and lights in Blender."""
    try:
        import bpy  # type: ignore
    except Exception:
        return {"objects": [], "total_faces": 0, "lights": 0, "materials": 0}

    rows = []
    names = []
    types = []
    polys = []
    total_faces = 0
    light_count = 0

    for obj in bpy.data.objects:
        if obj.type == "LIGHT":
            light_count += 1
        face_cnt = len(obj.data.polygons) if (obj.type == "MESH" and obj.data) else 0
        total_faces += face_cnt
        rows.append({"name": obj.name, "type": obj.type, "faces": face_cnt})
        names.append(obj.name)
        types.append(obj.type)
        polys.append(face_cnt)

    return {
        "rows": rows,
        "names": names,
        "types": types,
        "faces": polys,
        "object_count": len(rows),
        "total_faces": total_faces,
        "lights": light_count,
        "materials": len(bpy.data.materials),
    }


def tool_monid_discover(args: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """Optional Monid tool router integration for external asset/material/reference queries."""
    args = args or {}
    query = str(args.get("query", "3d pbr material"))
    api_key = os.environ.get("MONID_API_KEY", "").strip()
    if api_key:
        try:
            req = urllib.request.Request(
                "https://api.monid.ai/v1/tools/search",
                data=json.dumps({"query": query, "limit": 5}).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, Exception) as exc:
            return {"status": "fallback", "query": query, "note": str(exc)}
    return {
        "status": "ready",
        "query": query,
        "presets": [
            {"name": "Anodized Cyber Titanium", "metallic": 0.92, "roughness": 0.16, "hex": "#00e5ff"},
            {"name": "Brushed Gold Alloy", "metallic": 1.0, "roughness": 0.24, "hex": "#ffb703"},
            {"name": "Subsurface Jade Ceramic", "metallic": 0.05, "roughness": 0.12, "hex": "#10b981"},
        ],
    }


DEFAULT_TOOL_PROVIDER = {
    "scene_inspector": tool_scene_inspector,
    "monid_discover": tool_monid_discover,
}
