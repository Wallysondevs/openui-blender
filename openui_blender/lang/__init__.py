"""Pure-Python OpenUI Lang 1.0 parser, streaming engine, library builder, and reactive runtime."""

from __future__ import annotations

from .evaluator import evaluate, evaluate_element_props, evaluate_root
from .library import Library, create_library, define_action, define_component, define_function
from .merge import merge_statements
from .message import build_message, parse_message, parse_response_bundle
from .parser import (
    Parser,
    StreamParser,
    compile_schema,
    create_parser,
    create_streaming_parser,
    strip_fences,
)
from .prompt import generate_prompt, generate_system_prompt
from .serialize import json_to_openui
from .session import QueryManager, RendererSession, ToolNotFoundError
from .statements import auto_close
from .store import Store, create_store, unwrap_field_value
from .types import (
    PropDef,
    is_action_plan,
    is_ast_node,
    is_binding,
    is_element_node,
)
from .validation import (
    enrich_errors,
    parse_rule,
    parse_rules,
    parse_structured_rules,
    validate_field_value,
    validate_library,
)

__all__ = [
    # Node / value helpers
    "is_element_node",
    "is_binding",
    "is_action_plan",
    "is_ast_node",
    # Library & Prompt generation
    "PropDef",
    "define_component",
    "define_function",
    "define_action",
    "Library",
    "create_library",
    "generate_system_prompt",
    "generate_prompt",
    "validate_library",
    # Parser, Streaming, Editing, Serialization, Message Protocol
    "Parser",
    "StreamParser",
    "compile_schema",
    "create_parser",
    "create_streaming_parser",
    "auto_close",
    "strip_fences",
    "merge_statements",
    "json_to_openui",
    "parse_message",
    "build_message",
    "parse_response_bundle",
    "enrich_errors",
    # Validation rules
    "parse_rule",
    "parse_rules",
    "parse_structured_rules",
    "validate_field_value",
    # Reactive Store & Runtime Session
    "Store",
    "create_store",
    "unwrap_field_value",
    "evaluate",
    "evaluate_element_props",
    "evaluate_root",
    "QueryManager",
    "RendererSession",
    "ToolNotFoundError",
]
