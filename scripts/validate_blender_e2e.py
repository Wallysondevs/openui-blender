"""Automated End-to-End GUI & 3D Scene Verification inside Blender 4.0's live X11 event loop.

Usage on dry-snow:
  xvfb-run -a -s "-screen 0 1920x1080x24 +extension GLX +render -noreset" \
    blender -p 0 0 1920 1080 --python scripts/validate_blender_e2e.py
"""

from pathlib import Path
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bpy  # type: ignore
import openui_blender
from openui_blender.scene_ops import action_setup_studio_rig, action_spawn_primitive
from openui_blender.state_bridge import (
    patch_session_source,
    update_session_source,
)
from openui_blender.streaming import DEMO_PATCHES, DEMO_PROGRAMS, STREAM_CTRL

OUT_DIR = ROOT / "dist" / "screenshots"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def configure_eevee_and_viewport() -> None:
    """Enable EEVEE bloom + reflections and open the 3D Viewport Sidebar cleanly."""
    bpy.context.preferences.view.show_splash = False
    bpy.context.preferences.view.ui_scale = 1.12
    scene = bpy.context.scene
    if hasattr(scene, "eevee"):
        scene.eevee.use_bloom = True
        scene.eevee.bloom_intensity = 0.08
        scene.eevee.use_ssr = True
        scene.eevee.taa_samples = 16

    # Shift camera slightly left so HeroMesh sits centered in the viewport left of the N-panel
    cam = scene.camera
    if cam and cam.data:
        cam.data.shift_x = 0.14

    wm = bpy.context.window_manager
    for win in wm.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                for space in area.spaces:
                    if space.type == "VIEW_3D":
                        space.show_region_ui = True
                        space.show_region_toolbar = False
                        space.shading.type = "RENDERED"
                        space.shading.use_scene_lights_render = True
                        space.shading.use_scene_world_render = True
                        space.overlay.show_floor = False
                        space.overlay.show_axis_x = False
                        space.overlay.show_axis_y = False
                        space.overlay.show_cursor = False
                        space.overlay.show_extras = False
                        space.overlay.show_relationship_lines = False
                for region in area.regions:
                    if region.type == "UI" and hasattr(region, "active_panel_category"):
                        try:
                            region.active_panel_category = "OpenUI"
                        except Exception:
                            pass
                area.tag_redraw()


def start_async_openui_tab_focus() -> None:
    """Focus the Blender X11 window from a worker thread so Blender's event loop receives real clicks."""
    wm = bpy.context.window_manager
    win = wm.windows[0]
    win_h = win.height or 1080
    reg_x, reg_y, reg_w, reg_h = 1324, 131, 262, 856
    for area in win.screen.areas:
        if area.type == "VIEW_3D":
            for reg in area.regions:
                if reg.type == "UI" and reg.width > 40:
                    reg_x, reg_y, reg_w, reg_h = reg.x, reg.y, reg.width, reg.height
                    break

    top_y = win_h - (reg_y + reg_h)
    tab_x = reg_x + reg_w - 11
    tab_y = top_y + 188
    border_x = reg_x + 2
    border_y = top_y + 150

    def _worker():
        time.sleep(0.25)
        try:
            wid = subprocess.check_output(["xdotool", "search", "--name", "Blender"]).decode().splitlines()[0].strip()
            subprocess.run(["xdotool", "windowfocus", "--sync", wid], check=False)
            # Click OpenUI tab first
            subprocess.run(["xdotool", "mousemove", "--sync", str(tab_x), str(tab_y), "click", "1"], check=False)
            time.sleep(0.2)
            # Widen N-panel left border by 155px so all sliders, metrics & tabs fit comfortably
            subprocess.run(
                [
                    "xdotool",
                    "mousemove",
                    "--sync",
                    str(border_x),
                    str(border_y),
                    "mousedown",
                    "1",
                    "mousemove",
                    "--sync",
                    str(border_x - 155),
                    str(border_y),
                    "mouseup",
                    "1",
                ],
                check=False,
            )
            time.sleep(0.15)
            subprocess.run(["xdotool", "mousemove", "--sync", "520", "520"], check=False)
        except Exception as exc:
            print("[E2E] xdotool warning:", exc)

    threading.Thread(target=_worker, daemon=True).start()


def capture_x11(filename: str) -> None:
    out_path = OUT_DIR / filename
    subprocess.run(["import", "-window", "root", str(out_path)], check=True)
    print(f"[E2E] Captured real X11 GUI screenshot: {out_path.name} ({out_path.stat().st_size:,} bytes)")


_STAGE = 0


def _e2e_step_timer():
    global _STAGE
    prog = DEMO_PROGRAMS["cyberpunk_studio"]

    try:
        if _STAGE == 0:
            print("[E2E] Stage 0: Registering openui_blender & setting up Cyberpunk Suzanne studio...")
            openui_blender.register()
            action_spawn_primitive("monkey", "HeroMesh", "#00e5ff")
            action_setup_studio_rig("cyberpunk")
            configure_eevee_and_viewport()
            _STAGE = 1
            return 1.2

        if _STAGE == 1:
            start_async_openui_tab_focus()
            _STAGE = 2
            return 1.5  # Allow worker thread X11 click + N-panel resize + EEVEE compile

        if _STAGE == 2:
            cut1 = int(len(prog) * 0.42)
            STREAM_CTRL.is_streaming = True
            STREAM_CTRL.status_text = f"Streaming OpenUI... ({cut1}/{len(prog)} chars)"
            snap1 = update_session_source(prog[:cut1], is_streaming=True, scene=bpy.context.scene)
            assert snap1["root"] is not None, "Expected partial root during streaming!"
            configure_eevee_and_viewport()
            _STAGE = 3
            return 0.7

        if _STAGE == 3:
            capture_x11("01_streaming_partial.png")
            STREAM_CTRL.is_streaming = False
            snap2 = update_session_source(prog, is_streaming=False, scene=bpy.context.scene)
            stmt_cnt = (snap2.get("meta") or {}).get("statementCount", 0)
            STREAM_CTRL.status_text = f"Rendered ({stmt_cnt} statements)"
            assert snap2["root"] is not None
            assert len(snap2.get("errors") or []) == 0, f"Unexpected errors: {snap2.get('errors')}"

            hero = bpy.data.objects.get("HeroMesh")
            assert hero is not None and "OpenUI_Subsurf" in hero.modifiers
            bsdf = next(n for n in hero.active_material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            assert abs(bsdf.inputs["Metallic"].default_value - 0.88) < 0.02
            assert abs(bsdf.inputs["Roughness"].default_value - 0.16) < 0.02
            configure_eevee_and_viewport()
            _STAGE = 4
            return 0.7

        if _STAGE == 4:
            capture_x11("02_cyberpunk_shader_tab.png")
            bpy.ops.openui.set_state_value(state_key="$active_tab", value_json='"geo"')
            configure_eevee_and_viewport()
            _STAGE = 5
            return 0.6

        if _STAGE == 5:
            capture_x11("03_geometry_modifiers_tab.png")
            bpy.ops.openui.set_state_value(state_key="$active_tab", value_json='"scene"')
            configure_eevee_and_viewport()
            _STAGE = 6
            return 0.6

        if _STAGE == 6:
            capture_x11("04_scene_telemetry_table.png")
            bpy.ops.openui.set_state_value(state_key="$active_tab", value_json='"shader"')
            patch_snap = patch_session_source(
                DEMO_PATCHES["patch_crystal_array"], is_streaming=False, scene=bpy.context.scene
            )
            STREAM_CTRL.status_text = "Patched via mergeStatements() -> Crystal Array"
            assert patch_snap["root"] is not None
            hero_after = bpy.data.objects.get("HeroMesh")
            assert hero_after is not None and "OpenUI_Array" in hero_after.modifiers
            configure_eevee_and_viewport()
            _STAGE = 7
            return 0.9

        if _STAGE == 7:
            capture_x11("05_patched_crystal_array.png")
            print("[E2E] ALL BLENDER NATIVE UI + STREAMING + 3D SCENE BINDING CHECKS PASSED!")
            openui_blender.unregister()
            bpy.ops.wm.quit_blender()
            return None

    except Exception:
        import traceback

        traceback.print_exc()
        sys.exit(1)

    return None


bpy.context.preferences.view.show_splash = False
bpy.app.timers.register(_e2e_step_timer, first_interval=0.5)
