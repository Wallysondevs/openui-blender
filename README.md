# openui-blender

**Native OpenUI Lang 1.0 Streaming Parser, Reactive Runtime, and 3D Viewport UI Renderer for Blender 4.0+**

**Live 60 FPS Interactive Demo:** [https://openui-blender.wallyson.cyou/#demo](https://openui-blender.wallyson.cyou/#demo) · **1080p Showcase Video (47s MP4):** [Watch Demo](https://openui-blender.wallyson.cyou/openui_blender_demo.mp4) · **1-Click Blender Add-on (`.zip`):** [Release v1.0.0](https://github.com/Wallysondevs/openui-blender/releases/tag/v1.0.0)

Built for the **OpenUI "Burn the Chat" Buildathon — Track 01: Renderer ("Firestarter")**.

`openui-blender` brings [OpenUI Lang 1.0](https://openui.com/docs/openui-lang) natively into **Blender (`bpy`)** with **zero external dependencies**. Instead of replying inside a detached text chat window, AI models stream compact OpenUI Lang expressions that progressively assemble real, mouse-interactive Blender panels (`bpy.types.UILayout`) bound two-way to live 3D meshes, Principled BSDF shaders, non-destructive modifiers, lights, and scene telemetry.

![OpenUI Live Studio in Blender 4.x](dist/screenshots/02_cyberpunk_shader_tab.png)

| Geometry & Modifiers Tab | Scene `Query` Telemetry Table | Live `mergeStatements()` Patch |
| :---: | :---: | :---: |
| ![Geometry Tab](dist/screenshots/03_geometry_modifiers_tab.png) | ![Telemetry Table](dist/screenshots/04_scene_telemetry_table.png) | ![Patched Crystal Array](dist/screenshots/05_patched_crystal_array.png) |

---

## Highlights

- **100% OpenUI 1.0 Conformance (`openui_blender.lang` — 82/82 Tests Passing)**:
  - Pure-Python (stdlib-only) lexer, auto-closing streaming statement splitter, Pratt expression parser, positional-to-named schema materializer, reactive `$state` store, 14 `@Builtins`, custom `@Functions` & `@Actions`, `Query` / `Mutation` DAG runtime, `mergeStatements()` live patching, `jsonToOpenUI()` roundtrip serializer, `]]>openui:` message protocol, and deterministic `generateSystemPrompt()`.
  - Passes **59/59 Level 1** program/streaming/editing/validation fixtures and **12/12 Level 2** runtime interaction fixtures from the official `spec/fixtures/1.0` suite in **~0.08s**.
- **Real-Time Progressive Streaming inside Blender (`bpy.app.timers`)**:
  - Background SSE streaming worker feeds partial chunks at ~33 FPS onto Blender's main UI thread, rendering components live in the 3D Viewport Sidebar (`N-Panel > OpenUI`) while tokens arrive.
- **Two-Way Native `bpy.props` Reactive `$state` Bridge**:
  - Arbitrary LLM-declared `$variables` (`$roughness`, `$metallic`, `$base_color`, `$subdiv`, `$twist`, `$sun_energy`, `$cam_fov`, etc.) dynamically bind to native Blender sliders, color wheels, toggles, XYZ vectors, text inputs, and segmented selectors — updating both reactive UI expressions (`Metric`, `Progress`, ternary conditions) and live 3D scene properties at 60 FPS.
- **Zero Pip Dependencies — 1-Click `.zip` Install**:
  - Uses 100% Python 3.10+ standard library + `bpy`. Works out of the box in Blender 4.0, 4.1, 4.2, 4.3, and 4.4+ (includes both `bl_info` and `blender_manifest.toml`).
  - Includes **Built-in Live Streaming Presets** so anyone can test progressive streaming, 3D scene bindings, and incremental `mergeStatements()` patching immediately **even without an API key**, plus full OpenAI-compatible SSE support (OpenAI, Nebius Token Factory, Gemini, OpenRouter, Ollama) and optional **Monid** tool discovery.

---

## Quick Installation (Blender 4.0+)

1. Build the add-on archive (or download `dist/openui_blender.zip`):
   ```bash
   python3 scripts/build_addon_zip.py
   ```
2. Open **Blender 4.0+**:
   - **Blender 4.0 / 4.1**: `Edit -> Preferences -> Add-ons -> Install...` -> select `dist/openui_blender.zip` -> enable **OpenUI Live Studio**.
   - **Blender 4.2+**: `Edit -> Preferences -> Add-ons -> V (top-right menu) -> Install from Disk...` -> select `dist/openui_blender.zip`.
3. In the **3D Viewport**, press **`N`** to open the Sidebar and click the **`OpenUI`** tab:
   - Click **Cyber Studio** or **Arch Array** to immediately watch a live chunked OpenUI Lang 1.0 stream assemble native Blender controls and drive a 3D scene in real time.
   - Or open **OpenUI Source & API Config** to set any OpenAI-compatible endpoint + API key (`https://api.openai.com/v1`, `https://api.studio.nebius.com/v1`, `http://localhost:11434/v1`, etc.) and click **Stream UI** / **Patch UI**.

---

## Native Blender Component Library (`blender-studio@1.0.0`)

| Category | Components | Native Blender Rendering |
| :--- | :--- | :--- |
| **Layout** | `Stack`, `Card`, `Tabs`, `TabItem`, `Form`, `Separator` | `layout.column()`, `layout.row()`, collapsible `layout.box()`, segmented operator tabs |
| **Typography & Telemetry** | `Header`, `Text`, `Badge`, `Metric`, `Progress`, `Table`, `Col` | Wrapped labels, semantic status icons, KPI boxes, progress bars, aligned multi-column split grids |
| **Reactive Controls** | `Slider`, `ColorPicker`, `Toggle`, `Vector3`, `Input`, `Select`, `SelectItem` | Two-way `$state`-bound `layout.prop()` sliders, RGBA color wheels, toggles, XYZ vectors, segmented selectors |
| **Actions** | `Button` + `Action([...])` | `@Set`, `@Reset`, `@Run`, `@ToAssistant`, `@OpenUrl`, `@SpawnPrimitive`, `@SetupStudioRig`, `@ApplyMaterial`, `@AddModifier`, `@BindSceneProp`, `@FrameViewport` |
| **Custom `@Functions`** | `@HexColor`, `@Clamp`, `@DegToRad`, `@FormatUnit` | Pure synchronous 3D math & unit formatting helpers alongside all standard OpenUI 1.0 `@Builtins` |

---

## Example OpenUI Lang Program in Blender

```openui-lang
$primitive_kind = "monkey"
$base_color = "#00e5ff"
$metallic = 0.88
$roughness = 0.16
$subdiv = 2

stats = Query("scene_inspector", {}, { names: [], types: [], faces: [] })

root = Stack([
  Header("Cyberpunk LookDev Studio", "Live OpenUI 1.0 -> Native bpy", "sparkles"),
  Stack([
    Metric("Metallic", @FormatUnit($metallic * 100, "%", 0)),
    Metric("Roughness", @FormatUnit($roughness * 100, "%", 0))
  ], "row"),
  Card("Principled BSDF", [
    ColorPicker("Base Albedo", $base_color),
    Slider("Metallic", $metallic, 0.0, 1.0, 0.01),
    Slider("Roughness", $roughness, 0.0, 1.0, 0.01),
    Slider("Subdivision", $subdiv, 0, 4, 1)
  ], null, "material"),
  Button("Switch to Gold Rig", Action([
    @SetupStudioRig("warm_product"),
    @Set($base_color, "#ffb703"),
    @Set($metallic, 0.98)
  ]), "primary", "sun")
])
```

---

## Reusable SDK for Third-Party Blender Add-ons

Any Python or Blender developer can define their own custom OpenUI Lang 1.0 component library, generate system prompts, stream partial chunks, and render inside custom panels:

```python
from openui_blender import (
    PropDef,
    RendererSession,
    create_library,
    define_component,
)
from openui_blender.renderer import BlenderOpenUIRenderer

my_lib = create_library(
    root="RigPanel",
    components=[
        define_component("RigPanel", [PropDef("title", "string", required=True), PropDef("children", "array")]),
    ],
)

session = RendererSession(library=my_lib)
renderer = BlenderOpenUIRenderer(library=my_lib)

# Feed streaming chunks as they arrive:
snapshot = session.update('root = RigPanel("Character Controls", [', is_streaming=True)

# Inside any bpy.types.Panel.draw(self, context):
# renderer.draw(self.layout, context, session, snapshot=snapshot)
```

Try the standalone SDK example:

```bash
PYTHONPATH=. python3 examples/custom_addon_sdk_example.py
```

---

## Running Tests & Headless Blender Verification

```bash
# 1. Run unit & OpenUI 1.0 conformance fixture suite
python3 -m unittest discover -s tests -v

# 2. Run full Blender 4.x GUI + 3D Scene end-to-end verification (with Xvfb)
xvfb-run -a -s "-screen 0 1920x1080x24" blender --python scripts/validate_blender_e2e.py
```

---

## License

MIT
