"""openui-blender: Native OpenUI Lang 1.0 Streaming Renderer & SDK for Blender 4.0+."""

bl_info = {
    "name": "OpenUI Live Studio (OpenUI Lang 1.0 Renderer)",
    "author": "OpenUI Blender Contributors",
    "version": (1, 0, 0),
    "blender": (4, 0, 0),
    "location": "View3D > Sidebar (N-Panel) > OpenUI",
    "description": "Native streaming OpenUI Lang 1.0 parser, reactive runtime, and 3D Viewport UI renderer for Blender",
    "category": "Interface",
}

from .lang import (
    Library,
    PropDef,
    RendererSession,
    Store,
    auto_close,
    build_message,
    create_library,
    create_parser,
    create_store,
    create_streaming_parser,
    define_action,
    define_component,
    define_function,
    generate_system_prompt,
    is_action_plan,
    is_binding,
    is_element_node,
    json_to_openui,
    merge_statements,
    parse_message,
)
from .components import BLENDER_STUDIO_PREAMBLE, create_blender_library

__all__ = [
    "bl_info",
    "register",
    "unregister",
    "Library",
    "PropDef",
    "RendererSession",
    "Store",
    "auto_close",
    "build_message",
    "create_blender_library",
    "create_library",
    "create_parser",
    "create_store",
    "create_streaming_parser",
    "define_action",
    "define_component",
    "define_function",
    "generate_system_prompt",
    "is_action_plan",
    "is_binding",
    "is_element_node",
    "json_to_openui",
    "merge_statements",
    "parse_message",
    "BLENDER_STUDIO_PREAMBLE",
]


def register() -> None:
    import bpy  # type: ignore

    from .operators import OPERATOR_CLASSES
    from .panels import PANEL_CLASSES
    from .state_bridge import OpenUIStateSlot, OpenUIUIStateItem
    from .streaming import STREAM_CTRL

    bpy.utils.register_class(OpenUIStateSlot)
    bpy.utils.register_class(OpenUIUIStateItem)

    bpy.types.Scene.openui_slots = bpy.props.CollectionProperty(type=OpenUIStateSlot)
    bpy.types.Scene.openui_ui_items = bpy.props.CollectionProperty(type=OpenUIUIStateItem)
    bpy.types.Scene.openui_prompt = bpy.props.StringProperty(
        name="Prompt",
        description="Describe the 3D control surface or scene tools to stream in OpenUI Lang",
        default="Build a cyberpunk lookdev studio for Suzanne with shader, modifier, and lighting controls",
    )
    bpy.types.Scene.openui_api_base = bpy.props.StringProperty(
        name="API Base URL",
        description="OpenAI-compatible endpoint (OpenAI, Nebius Token Factory, Gemini, OpenRouter, Ollama)",
        default="https://api.openai.com/v1",
    )
    bpy.types.Scene.openui_model = bpy.props.StringProperty(
        name="Model",
        description="LLM model identifier",
        default="gpt-4o-mini",
    )
    bpy.types.Scene.openui_api_key = bpy.props.StringProperty(
        name="API Key",
        description="Bearer API key (optional when using local Ollama or built-in Live Demo streams)",
        default="",
        subtype="PASSWORD",
    )

    for cls in OPERATOR_CLASSES:
        bpy.utils.register_class(cls)
    for cls in PANEL_CLASSES:
        bpy.utils.register_class(cls)

    STREAM_CTRL.ensure_timer()


def unregister() -> None:
    import bpy  # type: ignore

    from .operators import OPERATOR_CLASSES
    from .panels import PANEL_CLASSES
    from .state_bridge import OpenUIStateSlot, OpenUIUIStateItem
    from .streaming import STREAM_CTRL

    STREAM_CTRL.stop()

    for cls in reversed(PANEL_CLASSES):
        bpy.utils.unregister_class(cls)
    for cls in reversed(OPERATOR_CLASSES):
        bpy.utils.unregister_class(cls)

    for attr in (
        "openui_slots",
        "openui_ui_items",
        "openui_prompt",
        "openui_api_base",
        "openui_model",
        "openui_api_key",
    ):
        if hasattr(bpy.types.Scene, attr):
            delattr(bpy.types.Scene, attr)

    bpy.utils.unregister_class(OpenUIUIStateItem)
    bpy.utils.unregister_class(OpenUIStateSlot)
