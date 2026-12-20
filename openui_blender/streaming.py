"""Non-blocking background SSE LLM streamer and live chunked demo presets for Blender."""

import json
import os
import queue
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

import bpy  # type: ignore

from .components import BLENDER_STUDIO_PREAMBLE
from .scene_ops import tool_scene_inspector
from .state_bridge import (
    get_active_library,
    get_active_session,
    patch_session_source,
    set_followup_callback,
    tag_redraw_all_views,
    update_session_source,
)

# ─────────────────────────────────────────────────────────────────────────────
# Built-in Live Streaming Presets (Zero-API-Key Instant Showcase + Patches)
# ─────────────────────────────────────────────────────────────────────────────

DEMO_PROGRAMS: Dict[str, str] = {
    "cyberpunk_studio": """$primitive_kind = "monkey"
$lighting_preset = "cyberpunk"
$base_color = "#00e5ff"
$metallic = 0.88
$roughness = 0.16
$emission_color = "#ff2a85"
$emission_strength = 1.8
$coat = 0.45
$subdiv = 2
$bevel_width = 0.015
$twist = 0
$array_count = 1
$scale = 1.05
$rotation_z = 24
$wireframe = false
$sun_energy = 5.5
$rim_energy = 7.5
$cam_fov = 52
$active_tab = "shader"

stats = Query("scene_inspector", {}, { names: ["HeroMesh"], types: ["MESH"], faces: [500], total_faces: 500 })

root = Stack([heroHdr, badgeBar, kpiStrip, studioTabs, presetCard])

heroHdr = Header("Cyberpunk LookDev Studio", "OpenUI Lang 1.0 -> Native Blender bpy", "sparkles")

badgeBar = Stack([
  Badge("Live Stream Ready", "success"),
  Badge($emission_strength > 1.0 ? "Neon Emissive ON" : "Standard PBR", "info")
], "row")

kpiStrip = Stack([
  Metric("Metallic", @FormatUnit($metallic * 100, "%", 0)),
  Metric("Roughness", @FormatUnit($roughness * 100, "%", 0)),
  Metric("Subdiv", $subdiv, "lvl")
], "row")

studioTabs = Tabs("main_tabs", [shaderTab, geoTab, lightTab, sceneTab], $active_tab)

shaderTab = TabItem("shader", "Shader", [
  Card("Principled BSDF Surface", [
    ColorPicker("Base Albedo", $base_color),
    Slider("Metallic", $metallic, 0.0, 1.0, 0.01),
    Slider("Roughness", $roughness, 0.0, 1.0, 0.01),
    Slider("Clearcoat", $coat, 0.0, 1.0, 0.01),
    Separator(),
    ColorPicker("Emission Tint", $emission_color),
    Slider("Emission Glow", $emission_strength, 0.0, 10.0, 0.1),
    Progress("Reflectivity Index", (1.0 - $roughness) * 100, 100)
  ], "Real-time Blender shader node sync", "material")
], "material")

geoTab = TabItem("geo", "Mesh", [
  Card("Mesh & Procedural Modifiers", [
    Select("Base Mesh", [
      SelectItem("monkey", "Suzanne"),
      SelectItem("torus", "Torus"),
      SelectItem("sphere", "Sphere"),
      SelectItem("crystal", "Crystal")
    ], $primitive_kind),
    Slider("Uniform Scale", $scale, 0.2, 3.0, 0.05),
    Slider("Turntable Z (deg)", $rotation_z, -180, 180, 1),
    Separator(),
    Slider("Subdivision Levels", $subdiv, 0, 4, 1),
    Slider("Bevel Width", $bevel_width, 0.0, 0.15, 0.005),
    Slider("Twist Angle", $twist, -180, 180, 5),
    Slider("Array Clones", $array_count, 1, 8, 1),
    Toggle("Show Wireframe Overlay", $wireframe)
  ], "Non-destructive modifier stack", "modifier")
], "modifier")

lightTab = TabItem("lights", "Light", [
  Card("3-Point Studio Rig & Camera", [
    Select("Studio Mood", [
      SelectItem("cyberpunk", "Cyber"),
      SelectItem("warm_product", "Gold"),
      SelectItem("dramatic_rim", "Rim"),
      SelectItem("clean_studio", "Clean")
    ], $lighting_preset),
    Slider("Key Light Energy", $sun_energy, 0.0, 10.0, 0.1),
    Slider("Rim Light Energy", $rim_energy, 0.0, 10.0, 0.1),
    Slider("Camera Focal (mm)", $cam_fov, 18, 120, 1)
  ], "Area lights + camera optics", "light")
], "light")

sceneTab = TabItem("scene", "Scene", [
  Card("Live Scene Outliner Query", [
    Table([
      Col("Object", stats.names),
      Col("Type", stats.types),
      Col("Polys", stats.faces)
    ])
  ], "Powered by OpenUI Query(scene_inspector)", "table")
], "table")

presetCard = Card("One-Click Art Direction Actions", [
  Stack([
    Button(" Brushed Gold", Action([
      @SetupStudioRig("warm_product"),
      @Set($lighting_preset, "warm_product"),
      @Set($base_color, "#ffb703"),
      @Set($metallic, 0.98),
      @Set($roughness, 0.19),
      @Set($emission_strength, 0.0)
    ]), "primary", "sun"),
    Button(" Cyber Neon", Action([
      @SetupStudioRig("cyberpunk"),
      @Set($lighting_preset, "cyberpunk"),
      @Set($base_color, "#00e5ff"),
      @Set($metallic, 0.88),
      @Set($roughness, 0.14),
      @Set($emission_strength, 2.6)
    ]), "secondary", "sparkles")
  ], "row"),
  Button("AI Patch: Morph into Crystal Array", Action([
    @ToAssistant("patch_crystal_array")
  ]), "secondary", "magic")
], null, "sliders", true)
""",
    "architectural_array": """$primitive_kind = "cube"
$lighting_preset = "clean_studio"
$base_color = "#e2e8f0"
$metallic = 0.15
$roughness = 0.32
$bevel_width = 0.06
$array_count = 4
$twist = 35
$scale = 0.75
$rotation_z = 18
$wireframe = true
$cam_fov = 42

root = Stack([
  Header("Parametric Array Sculptor", "Procedural Modifier Stack via OpenUI", "modifier"),
  Stack([
    Metric("Array Count", $array_count, "units"),
    Metric("Twist", @FormatUnit($twist, "deg", 0)),
    Metric("Bevel", @FormatUnit($bevel_width * 1000, "mm", 0))
  ], "row"),
  Card("Parametric Controls", [
    Slider("Clone Count", $array_count, 1, 10, 1),
    Slider("Helix Twist (deg)", $twist, -180, 180, 2),
    Slider("Chamfer Bevel", $bevel_width, 0.0, 0.2, 0.005),
    Slider("Module Scale", $scale, 0.2, 2.0, 0.05),
    ColorPicker("Architectural Finish", $base_color),
    Toggle("Blueprint Wireframe", $wireframe)
  ], "Live bpy.types.Modifier bindings", "cube"),
  Stack([
    Button("Reset Sculpture", Action([
      @Reset($twist),
      @Reset($array_count),
      @Set($wireframe, false)
    ]), "secondary", "reset"),
    Button("Dramatic Rim Light", Action([
      @SetupStudioRig("dramatic_rim"),
      @Set($lighting_preset, "dramatic_rim"),
      @Set($base_color, "#ff5500"),
      @Set($metallic, 0.75)
    ]), "primary", "light")
  ], "row")
])
""",
}

# Built-in incremental `mergeStatements` patch triggered by `@ToAssistant("patch_crystal_array")`!
DEMO_PATCHES: Dict[str, str] = {
    "patch_crystal_array": """$primitive_kind = "crystal"
$array_count = 3
$twist = 48
$base_color = "#a855f7"
$emission_color = "#22d3ee"
$emission_strength = 3.2
$scale = 0.72
heroHdr = Header("Crystal Resonance Array (Patched)", "Incremental mergeStatements() Live Edit", "sparkles")
"""
}


# ─────────────────────────────────────────────────────────────────────────────
# Thread-Safe Streaming State & Timer Pump
# ─────────────────────────────────────────────────────────────────────────────


class StreamController:
    def __init__(self) -> None:
        self.queue: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self.is_streaming: bool = False
        self.is_patch_mode: bool = False
        self.cancel_event = threading.Event()
        self.accumulated_text: str = ""
        self.chunks_received: int = 0
        self.status_text: str = "Idle"
        self.last_error: str = ""
        self._timer_registered: bool = False

    def ensure_timer(self) -> None:
        if not self._timer_registered:
            try:
                bpy.app.timers.register(_stream_timer_tick, first_interval=0.03, persistent=True)
                self._timer_registered = True
            except Exception:
                pass

    def stop(self) -> None:
        self.cancel_event.set()
        self.is_streaming = False
        self.status_text = "Stopped"


STREAM_CTRL = StreamController()


def _stream_timer_tick() -> Optional[float]:
    """Runs on Blender's main thread (~33 FPS) to drain incoming OpenUI Lang chunks safely."""
    latest_event: Optional[Dict[str, Any]] = None
    finished_event: Optional[Dict[str, Any]] = None
    error_event: Optional[Dict[str, Any]] = None

    while True:
        try:
            ev = STREAM_CTRL.queue.get_nowait()
        except queue.Empty:
            break
        kind = ev.get("kind")
        if kind == "chunk":
            latest_event = ev
        elif kind == "done":
            finished_event = ev
        elif kind == "error":
            error_event = ev

    if error_event is not None:
        STREAM_CTRL.is_streaming = False
        STREAM_CTRL.last_error = str(error_event.get("error", "Unknown stream error"))
        STREAM_CTRL.status_text = f"Error: {STREAM_CTRL.last_error[:60]}"
        tag_redraw_all_views()
        return 0.1

    if latest_event is not None and finished_event is None:
        text = latest_event["text"]
        is_patch = bool(latest_event.get("is_patch", False))
        if is_patch:
            patch_session_source(text, is_streaming=True)
        else:
            update_session_source(text, is_streaming=True)
        STREAM_CTRL.status_text = f"Streaming OpenUI... ({len(text)} chars)"

    if finished_event is not None:
        text = finished_event["text"]
        is_patch = bool(finished_event.get("is_patch", False))
        STREAM_CTRL.is_streaming = False
        if text.strip():
            if is_patch:
                snap = patch_session_source(text, is_streaming=False)
            else:
                snap = update_session_source(text, is_streaming=False)
            stmt_cnt = (snap.get("meta") or {}).get("statementCount", 0)
            STREAM_CTRL.status_text = f"Rendered ({stmt_cnt} statements)"
        else:
            STREAM_CTRL.status_text = "Completed (empty response)"

    return 0.03 if STREAM_CTRL.is_streaming else 0.15


# ─────────────────────────────────────────────────────────────────────────────
# Demo Chunk Streamer & Live OpenAI-Compatible SSE Streamer
# ─────────────────────────────────────────────────────────────────────────────


def start_demo_stream(preset_key: str = "cyberpunk_studio", is_patch: bool = False, chunk_size: int = 28, delay_s: float = 0.035) -> None:
    """Stream a built-in OpenUI Lang program chunk-by-chunk to demonstrate real-time progressive UI assembly."""
    program = DEMO_PATCHES.get(preset_key) if is_patch else DEMO_PROGRAMS.get(preset_key, DEMO_PROGRAMS["cyberpunk_studio"])
    if not program:
        return

    STREAM_CTRL.cancel_event.set()
    time.sleep(0.02)
    STREAM_CTRL.cancel_event = threading.Event()
    STREAM_CTRL.is_streaming = True
    STREAM_CTRL.is_patch_mode = is_patch
    STREAM_CTRL.accumulated_text = ""
    STREAM_CTRL.chunks_received = 0
    STREAM_CTRL.last_error = ""
    STREAM_CTRL.status_text = "Starting live OpenUI stream..."
    STREAM_CTRL.ensure_timer()

    # Pre-setup lighting rig smoothly when starting fresh demo
    if not is_patch:
        from .scene_ops import action_setup_studio_rig, action_spawn_primitive

        if preset_key == "cyberpunk_studio":
            action_spawn_primitive("monkey", "HeroMesh", "#00e5ff")
            action_setup_studio_rig("cyberpunk")
        elif preset_key == "architectural_array":
            action_spawn_primitive("cube", "HeroMesh", "#e2e8f0")
            action_setup_studio_rig("clean_studio")

    cancel_ev = STREAM_CTRL.cancel_event

    def _worker() -> None:
        buf = ""
        idx = 0
        total = len(program)
        while idx < total and not cancel_ev.is_set():
            piece = program[idx : idx + chunk_size]
            idx += chunk_size
            buf += piece
            STREAM_CTRL.accumulated_text = buf
            STREAM_CTRL.chunks_received += 1
            STREAM_CTRL.queue.put({"kind": "chunk", "text": buf, "is_patch": is_patch})
            time.sleep(delay_s)
        if not cancel_ev.is_set():
            STREAM_CTRL.queue.put({"kind": "done", "text": buf, "is_patch": is_patch})

    threading.Thread(target=_worker, daemon=True).start()


def start_llm_stream(
    user_prompt: str,
    api_base: str,
    api_key: str,
    model: str,
    edit_existing: bool = False,
) -> None:
    """Stream OpenUI Lang directly from any OpenAI-compatible Chat Completions SSE endpoint."""
    STREAM_CTRL.cancel_event.set()
    time.sleep(0.02)
    STREAM_CTRL.cancel_event = threading.Event()
    STREAM_CTRL.is_streaming = True
    STREAM_CTRL.is_patch_mode = edit_existing
    STREAM_CTRL.accumulated_text = ""
    STREAM_CTRL.chunks_received = 0
    STREAM_CTRL.last_error = ""
    STREAM_CTRL.status_text = f"Connecting to {model}..."
    STREAM_CTRL.ensure_timer()

    lib = get_active_library()
    session = get_active_session()
    existing_source = session.source_text if edit_existing else ""
    scene_stats = tool_scene_inspector()

    system_prompt = lib.prompt(
        preamble=BLENDER_STUDIO_PREAMBLE,
        edit_mode=edit_existing,
        bindings=True,
        tools=[
            {
                "name": "scene_inspector",
                "description": "Inspect objects, types, and polygon counts in the active Blender scene",
            },
            {
                "name": "monid_discover",
                "description": "Search PBR material and 3D reference presets via Monid tool router",
            },
        ],
    )

    messages = [{"role": "system", "content": system_prompt}]
    if edit_existing and existing_source.strip():
        messages.append({"role": "assistant", "content": existing_source})
        messages.append(
            {
                "role": "user",
                "content": (
                    f"Current Blender scene stats: {json.dumps(scene_stats)}\n"
                    f"Current $state: {json.dumps(session.store.snapshot())}\n"
                    f"Output ONLY the changed/added OpenUI Lang statements to patch the UI for: {user_prompt}"
                ),
            }
        )
    else:
        messages.append(
            {
                "role": "user",
                "content": (
                    f"Current Blender scene stats: {json.dumps(scene_stats)}\n"
                    f"Build a rich interactive OpenUI Lang control surface for: {user_prompt}"
                ),
            }
        )

    url = api_base.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "messages": messages,
        "stream": True,
        "temperature": 0.3,
    }
    headers = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
        "User-Agent": "openui-blender/1.0",
    }
    if api_key.strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"

    cancel_ev = STREAM_CTRL.cancel_event

    def _sse_worker() -> None:
        buf = ""
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=45) as resp:
                for raw_line in resp:
                    if cancel_ev.is_set():
                        return
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line or not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk_obj = json.loads(data_str)
                        choices = chunk_obj.get("choices") or []
                        if choices:
                            delta = choices[0].get("delta") or {}
                            piece = delta.get("content") or ""
                            if piece:
                                buf += piece
                                STREAM_CTRL.accumulated_text = buf
                                STREAM_CTRL.chunks_received += 1
                                STREAM_CTRL.queue.put(
                                    {"kind": "chunk", "text": buf, "is_patch": edit_existing}
                                )
                    except json.JSONDecodeError:
                        continue
            if not cancel_ev.is_set():
                STREAM_CTRL.queue.put({"kind": "done", "text": buf, "is_patch": edit_existing})
        except (urllib.error.URLError, Exception) as exc:
            STREAM_CTRL.queue.put({"kind": "error", "error": str(exc)})

    threading.Thread(target=_sse_worker, daemon=True).start()


def _handle_assistant_followup(message: str, _context_data: Any = None) -> None:
    """Handle @ToAssistant(...) actions triggered from OpenUI buttons."""
    msg = str(message or "").strip()
    if not msg:
        return
    if msg in DEMO_PATCHES:
        start_demo_stream(preset_key=msg, is_patch=True, chunk_size=22, delay_s=0.035)
        return

    scene = getattr(bpy.context, "scene", None)
    api_key = ""
    api_base = "https://api.openai.com/v1"
    model = "gpt-4o-mini"
    if scene is not None and hasattr(scene, "openui_api_key"):
        api_key = scene.openui_api_key.strip() or os.environ.get("OPENAI_API_KEY", "")
        api_base = scene.openui_api_base.strip() or api_base
        model = scene.openui_model.strip() or model

    if api_key or "localhost" in api_base or "127.0.0.1" in api_base:
        start_llm_stream(msg, api_base=api_base, api_key=api_key, model=model, edit_existing=True)


set_followup_callback(_handle_assistant_followup)
