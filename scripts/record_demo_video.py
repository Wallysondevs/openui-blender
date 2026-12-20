"""Record a smooth 1920x1080 H.264 MP4 showcase of OpenUI Live Studio (450 unique frames, 25s).

Pipes raw X11 frames via `xwd -root -silent` straight into `ffmpeg -f xwd_pipe`
with `-movflags +faststart` for instant web streaming and continuous smooth motion.
"""

import math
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

OUT_MP4 = ROOT / "dist" / "openui_blender_demo.mp4"
OUT_MP4.parent.mkdir(parents=True, exist_ok=True)


def smoothstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def lerp_hex(c1: str, c2: str, t: float) -> str:
    t = smoothstep(t)
    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    r = int(round(r1 + (r2 - r1) * t))
    g = int(round(g1 + (g2 - g1) * t))
    b = int(round(b1 + (b2 - b1) * t))
    return f"#{r:02x}{g:02x}{b:02x}"


def configure_fast_eevee_and_viewport() -> None:
    bpy.context.preferences.view.show_splash = False
    bpy.context.preferences.view.ui_scale = 1.12
    scene = bpy.context.scene
    if hasattr(scene, "eevee"):
        scene.eevee.use_bloom = True
        scene.eevee.bloom_intensity = 0.09
        scene.eevee.use_ssr = False
        scene.eevee.taa_samples = 2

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


FFMPEG_PROC: subprocess.Popen | None = None
TOTAL_FRAMES = 450  # 25.0 seconds @ 18 unique FPS -> encoded cleanly at 30fps
CUR_FRAME = -2


def _open_ffmpeg() -> subprocess.Popen:
    return subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "xwd_pipe",
            "-framerate",
            "18",
            "-i",
            "-",
            "-vf",
            "fps=30",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(OUT_MP4),
        ],
        stdin=subprocess.PIPE,
    )


def _pipe_x11_frame() -> None:
    assert FFMPEG_PROC is not None and FFMPEG_PROC.stdin is not None
    raw = subprocess.check_output(["xwd", "-root", "-silent"])
    FFMPEG_PROC.stdin.write(raw)


def _apply_frame_state(f: int) -> None:
    prog = DEMO_PROGRAMS["cyberpunk_studio"]
    patch_src = DEMO_PATCHES["patch_crystal_array"]
    session = get_active_session()

    base_rot = (18.0 + f * 2.6) % 360.0 - 180.0
    cam = bpy.context.scene.camera
    if cam:
        cam.location.z = 2.55 + 0.14 * math.sin(f * 0.07)

    # ── 0..59 (0.0s – 3.3s): Snappy progressive OpenUI Lang 1.0 streaming ──
    if f < 60:
        pct = (f + 1) / 60.0
        cut = max(16, int(len(prog) * pct))
        done = f == 59
        STREAM_CTRL.is_streaming = not done
        STREAM_CTRL.status_text = (
            f"Streaming OpenUI... ({cut}/{len(prog)} chars)"
            if not done
            else "Rendered (30 statements)"
        )
        update_session_source(prog[:cut], is_streaming=not done, scene=bpy.context.scene)
        apply_reactive_var_to_scene("$rotation_z", base_rot)

    # ── 60..143 (3.3s – 8.0s): Smooth PBR Shader & Color Picker sweeps ──
    elif f < 144:
        u = (f - 60) / 83.0
        wave = math.sin(u * math.pi)
        rough = round(0.52 - 0.44 * wave, 3)
        glow = round(0.6 + 4.6 * wave, 2)
        col = lerp_hex("#00e5ff", "#ff2a85", wave)
        session.store.set("$roughness", rough)
        session.store.set("$emission_strength", glow)
        session.store.set("$base_color", col)
        session.store.set("$rotation_z", round(base_rot, 1))
        apply_reactive_var_to_scene("$roughness", rough)
        apply_reactive_var_to_scene("$emission_strength", glow)
        apply_reactive_var_to_scene("$base_color", col)
        apply_reactive_var_to_scene("$rotation_z", base_rot)
        if f % 2 == 0:
            snap = refresh_evaluated_tree(scene=bpy.context.scene)
            sync_session_to_blender_slots(bpy.context.scene, session, snap.get("root"))

    # ── 144..245 (8.0s – 13.6s): Mesh & Modifiers Tab — Torus + Helix Twist + Array ──
    elif f < 246:
        if f == 144:
            bpy.ops.openui.set_state_value(state_key="$active_tab", value_json='"geo"')
        if f == 156:
            bpy.ops.openui.set_state_value(state_key="$primitive_kind", value_json='"torus"')
            apply_reactive_var_to_scene("$base_color", "#00f5d4")
            session.store.set("$base_color", "#00f5d4")
        if f >= 158:
            u = smoothstep((f - 158) / 87.0)
            twist = round(140.0 * math.sin(u * math.pi), 1)
            arr = 1 if u < 0.3 else (2 if u < 0.65 else 3)
            scale = round(0.95 - 0.18 * (arr - 1), 2)
            session.store.set("$twist", twist)
            session.store.set("$array_count", arr)
            session.store.set("$scale", scale)
            apply_reactive_var_to_scene("$twist", twist)
            apply_reactive_var_to_scene("$array_count", arr)
            apply_reactive_var_to_scene("$scale", scale)
        session.store.set("$rotation_z", round(base_rot, 1))
        apply_reactive_var_to_scene("$rotation_z", base_rot)
        if f % 2 == 0:
            snap = refresh_evaluated_tree(scene=bpy.context.scene)
            sync_session_to_blender_slots(bpy.context.scene, session, snap.get("root"))

    # ── 246..293 (13.6s – 16.3s): Live Telemetry Query("scene_inspector") Table ──
    elif f < 294:
        if f == 246:
            bpy.ops.openui.set_state_value(state_key="$active_tab", value_json='"scene"')
        apply_reactive_var_to_scene("$rotation_z", base_rot)

    # ── 294..359 (16.3s – 20.0s): One-Click "Brushed Gold" Studio Rig Action ──
    elif f < 360:
        if f == 294:
            bpy.ops.openui.set_state_value(state_key="$active_tab", value_json='"shader"')
            action_spawn_primitive("monkey", "HeroMesh", "#ffb703")
            action_setup_studio_rig("warm_product")
            session.store.set("$primitive_kind", "monkey")
            session.store.set("$lighting_preset", "warm_product")
            session.store.set("$base_color", "#ffb703")
            session.store.set("$metallic", 0.98)
            session.store.set("$roughness", 0.15)
            session.store.set("$emission_strength", 0.0)
            session.store.set("$array_count", 1)
            session.store.set("$twist", 0)
            session.store.set("$scale", 1.08)
            apply_reactive_var_to_scene("$array_count", 1)
            apply_reactive_var_to_scene("$twist", 0)
            apply_reactive_var_to_scene("$scale", 1.08)
            snap = refresh_evaluated_tree(scene=bpy.context.scene)
            sync_session_to_blender_slots(bpy.context.scene, session, snap.get("root"))
        u = (f - 294) / 65.0
        rough = round(0.12 + 0.16 * math.sin(u * math.pi), 3)
        session.store.set("$roughness", rough)
        apply_reactive_var_to_scene("$roughness", rough)
        apply_reactive_var_to_scene("$rotation_z", base_rot)
        if f % 2 == 0:
            snap = refresh_evaluated_tree(scene=bpy.context.scene)
            sync_session_to_blender_slots(bpy.context.scene, session, snap.get("root"))

    # ── 360..449 (20.0s – 25.0s): Live `mergeStatements()` Patch -> Crystal Resonance Array ──
    else:
        if f == 360:
            action_setup_studio_rig("cyberpunk")
        if f <= 388:
            pct = (f - 359) / 29.0
            pcut = max(8, int(len(patch_src) * pct))
            done = f == 388
            STREAM_CTRL.is_streaming = not done
            STREAM_CTRL.status_text = (
                f"Patching via mergeStatements()... ({pcut} chars)"
                if not done
                else "Patched: Crystal Resonance Array"
            )
            patch_session_source(patch_src[:pcut], is_streaming=not done, scene=bpy.context.scene)
        else:
            u = (f - 388) / 61.0
            glow = round(3.2 + 2.2 * math.sin(u * math.pi), 2)
            session.store.set("$emission_strength", glow)
            apply_reactive_var_to_scene("$emission_strength", glow)
            if f % 2 == 0:
                snap = refresh_evaluated_tree(scene=bpy.context.scene)
                sync_session_to_blender_slots(bpy.context.scene, session, snap.get("root"))
        apply_reactive_var_to_scene("$rotation_z", base_rot)

    configure_fast_eevee_and_viewport()


def _video_timer():
    global CUR_FRAME, FFMPEG_PROC

    try:
        if CUR_FRAME == -2:
            openui_blender.register()
            action_spawn_primitive("monkey", "HeroMesh", "#00e5ff")
            action_setup_studio_rig("cyberpunk")
            configure_fast_eevee_and_viewport()
            CUR_FRAME = -1
            return 1.0

        if CUR_FRAME == -1:
            start_async_openui_tab_focus()
            FFMPEG_PROC = _open_ffmpeg()
            CUR_FRAME = 0
            return 1.3

        if CUR_FRAME > 0:
            _pipe_x11_frame()
            if CUR_FRAME % 90 == 0:
                print(f"[Video] Encoded {CUR_FRAME}/{TOTAL_FRAMES} frames...")

        if CUR_FRAME >= TOTAL_FRAMES:
            assert FFMPEG_PROC is not None and FFMPEG_PROC.stdin is not None
            FFMPEG_PROC.stdin.close()
            rc = FFMPEG_PROC.wait(timeout=30)
            if rc != 0:
                raise RuntimeError(f"ffmpeg exited with code {rc}")
            print(f"[Video] DONE! Smooth MP4: {OUT_MP4} ({OUT_MP4.stat().st_size:,} bytes)")
            openui_blender.unregister()
            bpy.ops.wm.quit_blender()
            return None

        _apply_frame_state(CUR_FRAME)
        CUR_FRAME += 1
        return 0.04

    except Exception:
        import traceback

        traceback.print_exc()
        if FFMPEG_PROC and FFMPEG_PROC.stdin:
            try:
                FFMPEG_PROC.stdin.close()
            except Exception:
                pass
        sys.exit(1)


bpy.context.preferences.view.show_splash = False
bpy.app.timers.register(_video_timer, first_interval=0.4)
