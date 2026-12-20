"""Native Blender 3D Viewport N-Panel UI for OpenUI Live Studio & Source Inspector."""

import bpy  # type: ignore

from .icons import resolve_icon
from .renderer import BlenderOpenUIRenderer
from .state_bridge import get_active_library, get_active_session, get_last_snapshot
from .streaming import STREAM_CTRL

_SHARED_RENDERER: BlenderOpenUIRenderer | None = None


def _get_renderer() -> BlenderOpenUIRenderer:
    global _SHARED_RENDERER
    if _SHARED_RENDERER is None:
        _SHARED_RENDERER = BlenderOpenUIRenderer(library=get_active_library())
    return _SHARED_RENDERER


class VIEW3D_PT_openui_studio(bpy.types.Panel):
    """Primary OpenUI Lang 1.0 Generative UI Panel in the 3D Viewport Sidebar (N-Panel)."""

    bl_label = "OpenUI Live Studio"
    bl_idname = "VIEW3D_PT_openui_studio"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "OpenUI"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        session = get_active_session()
        snap = get_last_snapshot()

        # ── Top Prompt & Live Stream Launcher ──
        ctrl_box = layout.box()
        top = ctrl_box.row(align=True)
        top.label(text="AI -> Native Blender UI", icon=resolve_icon("sparkles", "SHADERFX"))
        if STREAM_CTRL.is_streaming:
            top.operator("openui.stop_stream", text="Stop", icon=resolve_icon("error", "CANCEL"))

        prompt_col = ctrl_box.column(align=True)
        if bpy.app.version >= (4, 1, 0):
            prompt_col.prop(scene, "openui_prompt", text="", placeholder="Describe 3D tools or studio UI...")
        else:
            prompt_col.prop(scene, "openui_prompt", text="")
        act_row = prompt_col.row(align=True)
        gen_op = act_row.operator("openui.stream_prompt", text="Stream UI", icon=resolve_icon("play", "PLAY"))
        gen_op.edit_mode = False
        if session.source_text.strip():
            patch_op = act_row.operator(
                "openui.stream_prompt",
                text="Patch UI",
                icon=resolve_icon("magic", "MODIFIER"),
            )
            patch_op.edit_mode = True
            act_row.operator("openui.reset_session", text="", icon=resolve_icon("trash", "TRASH"))

        # Quick Live Streaming Showcases (work immediately without API keys!)
        demo_row = ctrl_box.row(align=True)
        d1 = demo_row.operator("openui.stream_demo", text="Cyber Studio", icon=resolve_icon("monkey", "MESH_MONKEY"))
        d1.preset = "cyberpunk_studio"
        d1.instant = False
        d2 = demo_row.operator("openui.stream_demo", text="Arch Array", icon=resolve_icon("cube", "MESH_CUBE"))
        d2.preset = "architectural_array"
        d2.instant = False

        # Status bar
        status_row = ctrl_box.row(align=True)
        status_row.enabled = False
        st_icon = "FILE_REFRESH" if STREAM_CTRL.is_streaming else "CHECKMARK"
        status_row.label(text=STREAM_CTRL.status_text, icon=resolve_icon(st_icon, "INFO"))

        # ── Rendered OpenUI Component Tree ──
        if session.source_text.strip() or STREAM_CTRL.is_streaming:
            layout.separator()
            _get_renderer().draw(layout, context, session, snapshot=snap)


class VIEW3D_PT_openui_inspector(bpy.types.Panel):
    """Collapsible panel for API configuration & live OpenUI Lang 1.0 source diagnostics."""

    bl_label = "OpenUI Source & API Config"
    bl_idname = "VIEW3D_PT_openui_inspector"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "OpenUI"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        session = get_active_session()
        snap = get_last_snapshot() or {}
        meta = snap.get("meta") or {}
        errors = snap.get("errors") or []

        api_box = layout.box()
        api_box.label(text="LLM Endpoint (OpenAI / Nebius / Gemini / Ollama)", icon=resolve_icon("settings", "PREFERENCES"))
        col = api_box.column(align=True)
        col.prop(scene, "openui_api_base", text="Base URL")
        col.prop(scene, "openui_model", text="Model")
        col.prop(scene, "openui_api_key", text="API Key")

        diag_box = layout.box()
        diag_box.label(text="OpenUI Lang 1.0 Diagnostics", icon=resolve_icon("code", "CONSOLE"))
        dcol = diag_box.column(align=True)
        dcol.label(text=f"Statements: {meta.get('statementCount', 0)} | Incomplete: {meta.get('incomplete', False)}")
        dcol.label(text=f"Bound $state vars: {len(session.store.snapshot())} | Errors: {len(errors)}")

        for err in errors[:4]:
            erow = dcol.row(align=True)
            erow.alert = True
            msg = err.get("message") if isinstance(err, dict) else str(err)
            erow.label(text=str(msg)[:52], icon=resolve_icon("warning", "ERROR"))

        btn_row = diag_box.row(align=True)
        btn_row.operator("openui.copy_source", text="Copy / Edit .oui", icon=resolve_icon("code", "COPYDOWN"))
        btn_row.operator("openui.apply_raw_source", text="Reload .oui", icon=resolve_icon("refresh", "FILE_REFRESH"))


PANEL_CLASSES = (
    VIEW3D_PT_openui_studio,
    VIEW3D_PT_openui_inspector,
)
