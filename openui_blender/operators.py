"""Blender Operators for OpenUI action dispatch, streaming control, and panel interactions."""

import json
import os

import bpy  # type: ignore

from .scene_ops import apply_reactive_var_to_scene, sync_all_state_to_scene
from .state_bridge import (
    get_active_session,
    refresh_evaluated_tree,
    reset_active_session,
    sync_session_to_blender_slots,
    tag_redraw_all_views,
    update_session_source,
)
from .streaming import STREAM_CTRL, start_demo_stream, start_llm_stream


class OPENUI_OT_stream_demo(bpy.types.Operator):
    """Stream a built-in OpenUI Lang 1.0 studio preset live in real time"""

    bl_idname = "openui.stream_demo"
    bl_label = "Stream Live Demo"
    bl_options = {"REGISTER"}

    preset: bpy.props.StringProperty(default="cyberpunk_studio")
    instant: bpy.props.BoolProperty(default=False)

    def execute(self, context):
        if self.instant:
            from .streaming import DEMO_PROGRAMS
            from .scene_ops import action_setup_studio_rig, action_spawn_primitive

            prog = DEMO_PROGRAMS.get(self.preset, DEMO_PROGRAMS["cyberpunk_studio"])
            if self.preset == "cyberpunk_studio":
                action_spawn_primitive("monkey", "HeroMesh", "#00e5ff")
                action_setup_studio_rig("cyberpunk")
            elif self.preset == "architectural_array":
                action_spawn_primitive("cube", "HeroMesh", "#e2e8f0")
                action_setup_studio_rig("clean_studio")
            snap = update_session_source(prog, is_streaming=False, scene=context.scene)
            stmt_cnt = (snap.get("meta") or {}).get("statementCount", 0)
            STREAM_CTRL.status_text = f"Rendered ({stmt_cnt} statements)"
        else:
            start_demo_stream(preset_key=self.preset, is_patch=False)
        return {"FINISHED"}


class OPENUI_OT_stream_prompt(bpy.types.Operator):
    """Send prompt to an OpenAI-compatible LLM and stream OpenUI Lang live into Blender"""

    bl_idname = "openui.stream_prompt"
    bl_label = "Generate UI"
    bl_options = {"REGISTER"}

    edit_mode: bpy.props.BoolProperty(default=False)

    def execute(self, context):
        scene = context.scene
        prompt = scene.openui_prompt.strip()
        if not prompt:
            self.report({"WARNING"}, "Enter a prompt first (or click a Live Demo button)")
            return {"CANCELLED"}

        api_key = scene.openui_api_key.strip() or os.environ.get("OPENAI_API_KEY", "").strip()
        api_base = scene.openui_api_base.strip() or os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
        model = scene.openui_model.strip() or os.environ.get("OPENAI_MODEL", "gpt-4o-mini")

        is_local = "localhost" in api_base or "127.0.0.1" in api_base
        if not api_key and not is_local:
            self.report(
                {"INFO"},
                "No API key set — streaming built-in Live Demo! Configure an API key in API Settings for custom LLM calls.",
            )
            preset = "architectural_array" if "array" in prompt.lower() or "arch" in prompt.lower() else "cyberpunk_studio"
            start_demo_stream(preset_key=preset, is_patch=False)
            return {"FINISHED"}

        has_existing = bool(get_active_session().source_text.strip())
        start_llm_stream(
            user_prompt=prompt,
            api_base=api_base,
            api_key=api_key,
            model=model,
            edit_existing=(self.edit_mode and has_existing),
        )
        return {"FINISHED"}


class OPENUI_OT_stop_stream(bpy.types.Operator):
    """Stop the active OpenUI stream"""

    bl_idname = "openui.stop_stream"
    bl_label = "Stop Stream"

    def execute(self, _context):
        STREAM_CTRL.stop()
        tag_redraw_all_views()
        return {"FINISHED"}


class OPENUI_OT_trigger_action(bpy.types.Operator):
    """Execute an OpenUI Lang ActionExpression or Action([...]) plan"""

    bl_idname = "openui.trigger_action"
    bl_label = "Run OpenUI Action"
    bl_options = {"REGISTER", "UNDO"}

    label: bpy.props.StringProperty(default="")
    form_name: bpy.props.StringProperty(default="")
    action_json: bpy.props.StringProperty(default="")

    def execute(self, context):
        session = get_active_session()
        action_val = None
        if self.action_json:
            try:
                action_val = json.loads(self.action_json)
            except Exception:
                action_val = None

        session.trigger_action(
            action_val,
            form_name=(self.form_name or None),
            label=self.label,
        )
        snap = refresh_evaluated_tree(scene=context.scene)
        sync_all_state_to_scene(session.store.snapshot())
        if snap is not None:
            sync_session_to_blender_slots(context.scene, session, snap.get("root"))
        tag_redraw_all_views()
        return {"FINISHED"}


class OPENUI_OT_set_state_value(bpy.types.Operator):
    """Update a bound OpenUI $state variable from a Select button or bound Tab"""

    bl_idname = "openui.set_state_value"
    bl_label = "Select Option"
    bl_options = {"REGISTER", "UNDO"}

    state_key: bpy.props.StringProperty(default="")
    value_json: bpy.props.StringProperty(default="")

    def execute(self, context):
        if not self.state_key:
            return {"CANCELLED"}
        try:
            val = json.loads(self.value_json)
        except Exception:
            val = self.value_json

        session = get_active_session()
        session.store.set(self.state_key, val)
        apply_reactive_var_to_scene(self.state_key, val)
        snap = refresh_evaluated_tree(scene=context.scene)
        if snap is not None:
            sync_session_to_blender_slots(context.scene, session, snap.get("root"))
        tag_redraw_all_views()
        return {"FINISHED"}


class OPENUI_OT_toggle_card(bpy.types.Operator):
    """Collapse or expand a collapsible OpenUI Card"""

    bl_idname = "openui.toggle_card"
    bl_label = "Toggle Card"

    card_id: bpy.props.StringProperty(default="")

    def execute(self, context):
        scene = context.scene
        for item in scene.openui_ui_items:
            if item.item_id == self.card_id:
                item.collapsed = not item.collapsed
                tag_redraw_all_views()
                return {"FINISHED"}
        new_item = scene.openui_ui_items.add()
        new_item.item_id = self.card_id
        new_item.collapsed = True
        tag_redraw_all_views()
        return {"FINISHED"}


class OPENUI_OT_switch_tab(bpy.types.Operator):
    """Switch active TabItem inside an unbound OpenUI Tabs container"""

    bl_idname = "openui.switch_tab"
    bl_label = "Switch Tab"

    tabs_id: bpy.props.StringProperty(default="")
    tab_id: bpy.props.StringProperty(default="")

    def execute(self, context):
        scene = context.scene
        for item in scene.openui_ui_items:
            if item.item_id == self.tabs_id:
                item.active_tab = self.tab_id
                tag_redraw_all_views()
                return {"FINISHED"}
        new_item = scene.openui_ui_items.add()
        new_item.item_id = self.tabs_id
        new_item.active_tab = self.tab_id
        tag_redraw_all_views()
        return {"FINISHED"}


class OPENUI_OT_apply_raw_source(bpy.types.Operator):
    """Parse and render OpenUI Lang pasted into the Blender Text Editor datablock 'OpenUI_Source.oui'"""

    bl_idname = "openui.apply_raw_source"
    bl_label = "Render From Text Editor"

    def execute(self, context):
        txt_block = bpy.data.texts.get("OpenUI_Source.oui")
        if txt_block is None:
            session = get_active_session()
            txt_block = bpy.data.texts.new("OpenUI_Source.oui")
            txt_block.write(session.source_text or 'root = Stack([Header("Hello Blender", "Edit me in Scripting!")])\n')
            self.report({"INFO"}, "Created 'OpenUI_Source.oui' in Blender Text Editor")
        source = txt_block.as_string()
        update_session_source(source, is_streaming=False, scene=context.scene)
        return {"FINISHED"}


class OPENUI_OT_copy_source(bpy.types.Operator):
    """Copy the current OpenUI Lang source program to clipboard and Text Editor"""

    bl_idname = "openui.copy_source"
    bl_label = "Copy OpenUI Source"

    def execute(self, context):
        session = get_active_session()
        src = session.source_text or ""
        if context.window_manager:
            context.window_manager.clipboard = src
        txt_block = bpy.data.texts.get("OpenUI_Source.oui") or bpy.data.texts.new("OpenUI_Source.oui")
        txt_block.clear()
        txt_block.write(src)
        self.report({"INFO"}, f"Copied {len(src)} chars to clipboard & OpenUI_Source.oui")
        return {"FINISHED"}


class OPENUI_OT_reset_session(bpy.types.Operator):
    """Clear the current OpenUI Lang session"""

    bl_idname = "openui.reset_session"
    bl_label = "Clear UI"

    def execute(self, context):
        STREAM_CTRL.stop()
        reset_active_session()
        context.scene.openui_slots.clear()
        context.scene.openui_ui_items.clear()
        STREAM_CTRL.status_text = "Idle"
        tag_redraw_all_views()
        return {"FINISHED"}


OPERATOR_CLASSES = (
    OPENUI_OT_stream_demo,
    OPENUI_OT_stream_prompt,
    OPENUI_OT_stop_stream,
    OPENUI_OT_trigger_action,
    OPENUI_OT_set_state_value,
    OPENUI_OT_toggle_card,
    OPENUI_OT_switch_tab,
    OPENUI_OT_apply_raw_source,
    OPENUI_OT_copy_source,
    OPENUI_OT_reset_session,
)
