"""Native Blender Component Library definition for OpenUI Lang 1.0."""

from __future__ import annotations

import math
from typing import Any

from .lang import (
    Library,
    PropDef,
    create_library,
    define_action,
    define_component,
    define_function,
)


def _fn_hex_color(r: Any = 1.0, g: Any = 1.0, b: Any = 1.0) -> str:
    """Convert normalized [0..1] or [0..255] RGB values to a #RRGGBB hex color."""
    try:
        rf, gf, bf = float(r or 0), float(g or 0), float(b or 0)
    except (TypeError, ValueError):
        return "#ffffff"
    if max(rf, gf, bf) <= 1.0:
        rf, gf, bf = rf * 255.0, gf * 255.0, bf * 255.0
    ri = max(0, min(255, int(round(rf))))
    gi = max(0, min(255, int(round(gf))))
    bi = max(0, min(255, int(round(bf))))
    return f"#{ri:02x}{gi:02x}{bi:02x}"


def _fn_clamp(value: Any = 0.0, min_val: Any = 0.0, max_val: Any = 1.0) -> float:
    try:
        v = float(value)
        lo = float(min_val)
        hi = float(max_val)
        return max(lo, min(hi, v))
    except (TypeError, ValueError):
        return 0.0


def _fn_deg_to_rad(degrees: Any = 0.0) -> float:
    try:
        return round(math.radians(float(degrees)), 4)
    except (TypeError, ValueError):
        return 0.0


def _fn_format_unit(value: Any = 0.0, unit: Any = "", decimals: Any = 2) -> str:
    try:
        dec = max(0, min(6, int(decimals if decimals is not None else 2)))
        num = float(value)
        formatted = f"{num:.{dec}f}"
    except (TypeError, ValueError):
        formatted = str(value if value is not None else "")
    u = str(unit or "").strip()
    return f"{formatted} {u}".strip() if u else formatted


def create_blender_library() -> Library:
    """Build the standard Blender Studio OpenUI 1.0 component library."""
    components = [
        define_component(
            "Stack",
            [
                PropDef("children", type="array", required=True, description="Child UI components"),
                PropDef(
                    "direction",
                    type="string",
                    enum=["column", "row"],
                    default="column",
                    description="Layout axis: vertical column or horizontal row",
                ),
                PropDef("spacing", type="number", default=1.0, description="Spacing multiplier"),
            ],
            description="Lays out child components in a native Blender vertical column or horizontal row",
        ),
        define_component(
            "Card",
            [
                PropDef("title", type="string", required=True, description="Card title"),
                PropDef("children", type="array", description="Nested components inside the box"),
                PropDef("subtitle", type="string", description="Optional secondary caption"),
                PropDef("icon", type="string", description="Blender or semantic icon name"),
                PropDef("collapsible", type="boolean", default=False, description="Allow collapsing"),
            ],
            description="A native Blender boxed panel section with title, optional icon, and children",
        ),
        define_component(
            "Header",
            [
                PropDef("title", type="string", required=True, description="Primary title text"),
                PropDef("subtitle", type="string", description="Optional subtitle line"),
                PropDef("icon", type="string", description="Header icon identifier"),
            ],
            description="Prominent section header with icon and subtitle",
        ),
        define_component(
            "Text",
            [
                PropDef("text", type="string", required=True, description="Text content"),
                PropDef(
                    "variant",
                    type="string",
                    enum=["body", "heading", "muted", "code"],
                    default="body",
                    description="Typography style",
                ),
                PropDef("icon", type="string", description="Optional inline icon"),
            ],
            description="Word-wrapped native text label",
        ),
        define_component(
            "Badge",
            [
                PropDef("text", type="string", required=True, description="Short badge label"),
                PropDef(
                    "tone",
                    type="string",
                    enum=["info", "success", "warning", "error", "gray", "green", "red"],
                    default="info",
                    description="Semantic badge tone",
                ),
            ],
            description="Compact status pill with semantic icon",
        ),
        define_component(
            "Metric",
            [
                PropDef("label", type="string", required=True, description="Metric title"),
                PropDef("value", type=["number", "string"], required=True, description="Metric value"),
                PropDef("unit", type="string", description="Optional unit suffix (e.g. tris, W, mm)"),
            ],
            description="Compact KPI/telemetry readout for 3D scene or shader parameters",
        ),
        define_component(
            "Progress",
            [
                PropDef("label", type="string", required=True, description="Progress label"),
                PropDef("value", type="number", required=True, description="Current progress value"),
                PropDef("max", type="number", default=100.0, description="Maximum value"),
            ],
            description="Visual progress / factor bar",
        ),
        define_component(
            "Separator",
            [],
            description="Horizontal visual divider",
        ),
        define_component(
            "Slider",
            [
                PropDef("label", type="string", required=True, description="Slider label"),
                PropDef("value", type="number", bindable=True, description="Two-way bound $number variable"),
                PropDef("min", type="number", default=0.0, description="Minimum value"),
                PropDef("max", type="number", default=1.0, description="Maximum value"),
                PropDef("step", type="number", default=0.01, description="Step increment"),
            ],
            description="Native mouse-draggable numeric slider bound to a $state variable",
        ),
        define_component(
            "Toggle",
            [
                PropDef("label", type="string", required=True, description="Toggle label"),
                PropDef("value", type="boolean", bindable=True, description="Two-way bound $boolean variable"),
            ],
            description="Native boolean toggle button / checkbox bound to a $state variable",
        ),
        define_component(
            "ColorPicker",
            [
                PropDef("label", type="string", required=True, description="Color property label"),
                PropDef(
                    "value",
                    type="string",
                    bindable=True,
                    description="Two-way bound hex color string (e.g. '#00e5ff') on a $state variable",
                ),
            ],
            description="Native Blender RGB/HSV color swatch and popup wheel bound to a $state variable",
        ),
        define_component(
            "Vector3",
            [
                PropDef("label", type="string", required=True, description="3D vector label"),
                PropDef("value", type="array", bindable=True, description="Two-way bound [x, y, z] $state array"),
            ],
            description="Native 3-axis XYZ vector input for location, rotation, or scale",
        ),
        define_component(
            "Input",
            [
                PropDef("name", type="string", required=True, description="Field identifier / label"),
                PropDef("placeholder", type="string", description="Placeholder hint"),
                PropDef("value", type="string", bindable=True, description="Two-way bound $string variable"),
                PropDef("rules", type="object", description="Validation rules (e.g. { required: true })"),
            ],
            description="Native text input field with optional validation rules",
        ),
        define_component(
            "Select",
            [
                PropDef("name", type="string", required=True, description="Dropdown / selector label"),
                PropDef(
                    "items",
                    type="array",
                    required=True,
                    items_ref="SelectItem",
                    description="Available SelectItem options",
                ),
                PropDef("value", type="string", bindable=True, description="Two-way bound selected option value"),
                PropDef(
                    "mode",
                    type="string",
                    enum=["segmented", "dropdown"],
                    default="segmented",
                    description="Display as segmented pills or dropdown menu",
                ),
            ],
            description="Option selector rendered as native Blender segmented buttons or popup menu",
        ),
        define_component(
            "SelectItem",
            [
                PropDef("value", type="string", required=True, description="Option value"),
                PropDef("label", type="string", required=True, description="Option display label"),
            ],
            description="Single option inside a Select component",
        ),
        define_component(
            "Tabs",
            [
                PropDef("name", type="string", required=True, description="Tab group identifier"),
                PropDef(
                    "tabs",
                    type="array",
                    required=True,
                    items_ref="TabItem",
                    description="List of TabItem sections",
                ),
                PropDef("active", type="string", bindable=True, description="Active tab id ($state optional)"),
            ],
            description="Multi-tab workspace switcher inside a Blender panel",
        ),
        define_component(
            "TabItem",
            [
                PropDef("id", type="string", required=True, description="Unique tab id"),
                PropDef("label", type="string", required=True, description="Tab button label"),
                PropDef("children", type="array", required=True, description="Components inside this tab"),
                PropDef("icon", type="string", description="Optional tab icon"),
            ],
            description="One tab pane within a Tabs component",
        ),
        define_component(
            "Button",
            [
                PropDef("label", type="string", required=True, description="Button text"),
                PropDef(
                    "action",
                    type="action",
                    description="ActionExpression or Action([...]) plan to run when clicked",
                ),
                PropDef(
                    "variant",
                    type="string",
                    enum=["primary", "secondary", "danger"],
                    default="secondary",
                    description="Visual emphasis",
                ),
                PropDef("icon", type="string", description="Optional button icon"),
            ],
            description="Interactive native Blender operator button that runs OpenUI actions",
        ),
        define_component(
            "Form",
            [
                PropDef("name", type="string", required=True, description="Form scope identifier"),
                PropDef("children", type="array", required=True, description="Form fields and submit buttons"),
            ],
            description="Groups inputs under a named form scope for validation and action state snapshots",
        ),
        define_component(
            "Table",
            [
                PropDef(
                    "columns",
                    type="array",
                    required=True,
                    items_ref="Col",
                    description="Table columns built from Col(...)",
                ),
            ],
            description="Aligned multi-column data grid rendered with native Blender split rows",
        ),
        define_component(
            "Col",
            [
                PropDef("label", type="string", required=True, description="Column header text"),
                PropDef("data", type="array", description="Cell values in this column"),
            ],
            description="Single column definition for Table",
        ),
    ]

    functions = [
        define_function(
            "HexColor",
            [
                PropDef("r", type="number", required=True),
                PropDef("g", type="number", required=True),
                PropDef("b", type="number", required=True),
            ],
            fn=_fn_hex_color,
            returns="string",
            description="Converts RGB numbers (0..1 or 0..255) into a #rrggbb hex string",
        ),
        define_function(
            "Clamp",
            [
                PropDef("value", type="number", required=True),
                PropDef("min_val", type="number", required=True),
                PropDef("max_val", type="number", required=True),
            ],
            fn=_fn_clamp,
            returns="number",
            description="Clamps value between min_val and max_val",
        ),
        define_function(
            "DegToRad",
            [PropDef("degrees", type="number", required=True)],
            fn=_fn_deg_to_rad,
            returns="number",
            description="Converts degrees to radians",
        ),
        define_function(
            "FormatUnit",
            [
                PropDef("value", type="number", required=True),
                PropDef("unit", type="string", required=False, default=""),
                PropDef("decimals", type="number", required=False, default=2),
            ],
            fn=_fn_format_unit,
            returns="string",
            description="Formats a numeric value with fixed decimals and unit suffix",
        ),
    ]

    actions = [
        define_action(
            "SpawnPrimitive",
            [
                PropDef(
                    "kind",
                    type="string",
                    required=True,
                    description="Mesh type: monkey, torus, cube, sphere, icosphere, cylinder, crystal",
                ),
                PropDef("name", type="string", default="HeroMesh", description="Object name in Blender"),
                PropDef("color", type="string", default="#00e5ff", description="Initial hex base color"),
            ],
            description="Spawns or replaces a 3D mesh primitive in the active Blender scene with a Principled BSDF material",
        ),
        define_action(
            "SetupStudioRig",
            [
                PropDef(
                    "preset",
                    type="string",
                    required=True,
                    description="Lighting preset: cyberpunk, warm_product, clean_studio, dramatic_rim",
                ),
            ],
            description="Configures 3-point studio lighting, world background, camera framing, and rendered shading",
        ),
        define_action(
            "ApplyMaterial",
            [
                PropDef("target", type="string", required=True, description="Target object name or 'active'"),
                PropDef("base_color", type="string", default="#00e5ff"),
                PropDef("metallic", type="number", default=0.5),
                PropDef("roughness", type="number", default=0.25),
                PropDef("emission_strength", type="number", default=0.0),
            ],
            description="Applies live Principled BSDF shader parameters to a 3D object",
        ),
        define_action(
            "AddModifier",
            [
                PropDef("target", type="string", required=True, description="Target object name or 'active'"),
                PropDef(
                    "mod_type",
                    type="string",
                    required=True,
                    description="Modifier: SUBSURF, BEVEL, WIREFRAME, ARRAY, SIMPLE_DEFORM",
                ),
                PropDef("value", type="number", default=2.0, description="Levels, width, or count"),
            ],
            description="Adds or updates a non-destructive modifier on the target mesh",
        ),
        define_action(
            "BindSceneProp",
            [
                PropDef("state_var", type="string", required=True, description="State variable name e.g. '$roughness'"),
                PropDef("target", type="string", required=True, description="Object name or 'active' or 'world'"),
                PropDef("property_name", type="string", required=True, description="Scene property key"),
            ],
            description="Explicitly binds a reactive $variable to a live Blender 3D property",
        ),
        define_action(
            "FrameViewport",
            [
                PropDef("shading", type="string", default="MATERIAL", description="SOLID, MATERIAL, or RENDERED"),
            ],
            description="Frames the 3D viewport camera around the scene and sets viewport shading",
        ),
    ]

    return create_library(
        components=components,
        root="Stack",
        functions=functions,
        actions=actions,
        library_id="blender-studio",
        version="1.0.0",
    )


BLENDER_STUDIO_PREAMBLE = """You are an AI 3D Technical Director embedded natively inside Blender 4.x.
Instead of replying with chat prose, ALWAYS respond in OpenUI Lang (`root = Stack([...])`) to build
a live, interactive native Blender control surface in the 3D Viewport sidebar.

Guidelines for Blender interfaces:
1. Declare reactive `$state` variables at the top for parameters the user will tweak live in 3D:
   - Material channels: `$base_color = "#00e5ff"`, `$metallic = 0.85`, `$roughness = 0.18`, `$emission_color = "#ff2a85"`, `$emission_strength = 1.5`, `$coat = 0.3`
   - Transform & geometry: `$scale = 1.0`, `$rotation_z = 25`, `$location = [0, 0, 0]`, `$subdiv = 2`, `$bevel_width = 0.03`, `$wireframe = false`, `$array_count = 1`
   - Lighting & camera: `$sun_energy = 4.5`, `$rim_energy = 8.0`, `$world_strength = 0.6`, `$cam_fov = 50`
   These reactive `$variables` automatically drive the active 3D object, Principled BSDF shader, modifiers, and studio lights in real time as the user drags sliders or color pickers!
2. Organize controls into clean `Card` sections or `Tabs`, pair inputs with live reactive `Metric` readouts (e.g. `Metric("Roughness", @FormatUnit($roughness * 100, "%", 0))`), and provide `Button` actions using `Action([@SpawnPrimitive(...), @SetupStudioRig(...), @Set(...), @ToAssistant(...)])` so users can orchestrate the 3D scene by clicking instead of typing.
"""
