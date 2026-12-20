"""Record a crisp 1920x1080 H.264 MP4 showcase of OpenUI Live Studio inside Blender 4.0's live X11 loop.

Usage on dry-snow:
  xvfb-run -a -s "-screen 0 1920x1080x24 +extension GLX +render -noreset" \
    blender -p 0 0 1920 1080 --python scripts/record_demo_video.py
"""

import math
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bpy  # type: ignore
import openui_blender
from openui_blender.scene_ops import (
    action_setup_studio_rig,
    action_spawn_primitive,
    apply_reactive_var_to_scene,
)
from openui_blender.state_bridge import (
    get_active_session,
    patch_session_source,
    refresh_evaluated_tree,
    sync_session_to_blender_slots,
    update_session_source,
)
from openui_blender.streaming import DEMO_PATCHES, DEMO_PROGRAMS, STREAM_CTRL

FRAMES_DIR = ROOT / "dist" / "video_frames"
OUT_MP4 = ROOT / "dist" / "openui_blender_demo.mp4"

if FRAMES_DIR.exists():
    shutil.rmtree(FRAMES_DIR)
FRAMES_DIR.mkdir(parents=True, exist_ok=True)


def configure_eevee_and_viewport() -> None:
    bpy.context.preferences.view.show_splash = False
    bpy.context.preferences.view.ui_scale = 1.12
    scene = bpy.context.scene
    if hasattr(scene, "eevee"):
        scene.eevee.use_bloom = True
        scene.eevee.bloom_intensity = 0.08
        scene.eevee.use_ssr = True
        scene.eevee.taa_samples = 16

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
            subprocess.run(["xdotool", "mousemove", "--sync", str(tab_x), str(tab_y), "click", "1"], check=False)
            time.sleep(0.2)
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
            print("[Video] xdotool warning:", exc)

    threading.Thread(target=_worker, daemon=True).start()


_FRAME_IDX = 0


def snap_x11_frame(repeat: int = 1) -> None:
    global _FRAME_IDX
    fp = FRAMES_DIR / f"frame_{_FRAME_IDX:04d}.png"
    subprocess.run(["import", "-window", "root", str(fp)], check=True)
    _FRAME_IDX += 1
    for _ in range(repeat - 1):
        dup = FRAMES_DIR / f"frame_{_FRAME_IDX:04d}.png"
        shutil.copyfile(fp, dup)
        _FRAME_IDX += 1


def _build_timeline_actions():
    prog = DEMO_PROGRAMS["cyberpunk_studio"]
    patch_src = DEMO_PATCHES["patch_crystal_array"]

    def _init():
        openui_blender.register()
        action_spawn_primitive("monkey", "HeroMesh", "#00e5ff")
        action_setup_studio_rig("cyberpunk")
        configure_eevee_and_viewport()

    yield (_init, 1.2, 0)
    yield (start_async_openui_tab_focus, 1.5, 4)

    # Phase 1: Progressive OpenUI Lang 1.0 Streaming (32 chunks)
    steps = 32
    for i in range(1, steps + 1):
        def _stream_step(idx=i):
            cut = int(len(prog) * (idx / steps))
            done = idx == steps
            STREAM_CTRL.is_streaming = not done
            STREAM_CTRL.status_text = (
                f"Streaming OpenUI... ({cut}/{len(prog)} chars)"
                if not done
                else "Rendered (19 statements)"
            )
            update_session_source(prog[:cut], is_streaming=not done, scene=bpy.context.scene)
            apply_reactive_var_to_scene("$rotation_z", 8.0 + idx * 0.8)
            configure_eevee_and_viewport()

        yield (_stream_step, 0.22, 12 if i == steps else 3)

    # Phase 2: Live PBR Shader Slider Sweeps (Roughness, Emission, Turntable)
    for i in range(18):
        def _shader_step(idx=i):
            session = get_active_session()
            t = idx / 17.0
            rough = round(0.58 - 0.46 * math.sin(t * math.pi), 3)
            glow = round(0.4 + 4.8 * math.sin(t * math.pi), 2)
            rot = round(34.0 + idx * 5.5, 1)
            session.store.set("$roughness", rough)
            session.store.set("$emission_strength", glow)
            session.store.set("$rotation_z", rot)
            apply_reactive_var_to_scene("$roughness", rough)
            apply_reactive_var_to_scene("$emission_strength", glow)
            apply_reactive_var_to_scene("$rotation_z", rot)
            snap = refresh_evaluated_tree(scene=bpy.context.scene)
            sync_session_to_blender_slots(bpy.context.scene, session, snap.get("root"))
            configure_eevee_and_viewport()

        yield (_shader_step, 0.2, 3)

    # Phase 3: Geometry & Modifiers Tab
    def _switch_geo():
        bpy.ops.openui.set_state_value(state_key="$active_tab", value_json='"geo"')
        configure_eevee_and_viewport()

    yield (_switch_geo, 0.3, 12)

    def _switch_torus():
        bpy.ops.openui.set_state_value(state_key="$primitive_kind", value_json='"torus"')
        configure_eevee_and_viewport()

    yield (_switch_torus, 0.35, 10)

    for i in range(12):
        def _geo_step(idx=i):
            session = get_active_session()
            twist = round(idx * 10.0, 1)
            bevel = round(0.01 + idx * 0.007, 3)
            rot = round(130.0 + idx * 6.5, 1)
            session.store.set("$twist", twist)
            session.store.set("$bevel_width", bevel)
            session.store.set("$rotation_z", rot)
            apply_reactive_var_to_scene("$twist", twist)
            apply_reactive_var_to_scene("$bevel_width", bevel)
            apply_reactive_var_to_scene("$rotation_z", rot)
            snap = refresh_evaluated_tree(scene=bpy.context.scene)
            sync_session_to_blender_slots(bpy.context.scene, session, snap.get("root"))
            configure_eevee_and_viewport()

        yield (_geo_step, 0.2, 3)

    # Phase 4: Telemetry Tab (Live Query("scene_inspector") Table!)
    def _switch_telemetry():
        bpy.ops.openui.set_state_value(state_key="$active_tab", value_json='"scene"')
        configure_eevee_and_viewport()

    yield (_switch_telemetry, 0.3, 20)

    # Phase 5: One-Click "Brushed Gold" Art Direction Action
    def _gold_action():
        session = get_active_session()
        bpy.ops.openui.set_state_value(state_key="$active_tab", value_json='"shader"')
        action_spawn_primitive("monkey", "HeroMesh", "#ffb703")
        action_setup_studio_rig("warm_product")
        session.store.set("$primitive_kind", "monkey")
        session.store.set("$lighting_preset", "warm_product")
        session.store.set("$base_color", "#ffb703")
        session.store.set("$metallic", 0.98)
        session.store.set("$roughness", 0.18)
        session.store.set("$emission_strength", 0.0)
        snap = refresh_evaluated_tree(scene=bpy.context.scene)
        sync_session_to_blender_slots(bpy.context.scene, session, snap.get("root"))
        configure_eevee_and_viewport()

    yield (_gold_action, 0.5, 10)

    for i in range(12):
        def _gold_spin(idx=i):
            apply_reactive_var_to_scene("$rotation_z", 18.0 + idx * 6.5)
            configure_eevee_and_viewport()

        yield (_gold_spin, 0.2, 3)

    # Phase 6: Incremental `mergeStatements()` Patch -> Crystal Resonance Array!
    p_steps = 10
    for i in range(1, p_steps + 1):
        def _patch_step(idx=i):
            if idx == 1:
                action_setup_studio_rig("cyberpunk")
            pcut = int(len(patch_src) * (idx / p_steps))
            done = idx == p_steps
            STREAM_CTRL.is_streaming = not done
            STREAM_CTRL.status_text = (
                f"Patching via mergeStatements()... ({pcut} chars)"
                if not done
                else "Patched: Crystal Resonance Array"
            )
            patch_session_source(patch_src[:pcut], is_streaming=not done, scene=bpy.context.scene)
            configure_eevee_and_viewport()

        yield (_patch_step, 0.25, 14 if i == p_steps else 3)

    for i in range(12):
        def _final_spin(idx=i):
            apply_reactive_var_to_scene("$rotation_z", 12.0 + idx * 7.0)
            configure_eevee_and_viewport()

        yield (_final_spin, 0.2, 3)


_TIMELINE = list(_build_timeline_actions())
_CURSOR = 0
_PENDING_REPEAT = 0


def _video_timer():
    global _CURSOR, _PENDING_REPEAT

    try:
        if _PENDING_REPEAT > 0:
            snap_x11_frame(repeat=_PENDING_REPEAT)
            _PENDING_REPEAT = 0

        if _CURSOR >= len(_TIMELINE):
            print(f"[Video] Captured {_FRAME_IDX} total frames. Encoding H.264 MP4...")
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-framerate",
                    "12",
                    "-i",
                    str(FRAMES_DIR / "frame_%04d.png"),
                    "-vf",
                    "fps=30,scale=1920:1080:flags=lanczos",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "medium",
                    "-crf",
                    "18",
                    "-pix_fmt",
                    "yuv420p",
                    str(OUT_MP4),
                ],
                check=True,
            )
            print(f"[Video] Saved 1080p MP4: {OUT_MP4} ({OUT_MP4.stat().st_size:,} bytes)")
            openui_blender.unregister()
            bpy.ops.wm.quit_blender()
            return None

        fn, wait_s, repeat_frames = _TIMELINE[_CURSOR]
        _CURSOR += 1
        fn()
        _PENDING_REPEAT = repeat_frames
        return wait_s

    except Exception:
        import traceback

        traceback.print_exc()
        sys.exit(1)


bpy.context.preferences.view.show_splash = False
bpy.app.timers.register(_video_timer, first_interval=0.5)
