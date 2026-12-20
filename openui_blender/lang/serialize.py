"""ElementNode -> OpenUI Lang source text serializer (port of serialize.ts, spec section 9.2)."""

from __future__ import annotations

import json
import re
from typing import Any

from .builtins import get_call_defs
from .parser import compile_schema, resolve_schema_and_root
from .types import (
    UNSET,
    is_action_plan,
    is_ast_node,
    is_binding,
    is_element_node,
    js_to_string,
)

_PRECEDENCE: dict[str, int] = {
    "||": 2,
    "&&": 3,
    "==": 4,
    "!=": 4,
    ">": 5,
    "<": 5,
    ">=": 5,
    "<=": 5,
    "+": 6,
    "-": 6,
    "*": 7,
    "/": 7,
    "%": 7,
}

_IDENT_KEY_RE = re.compile(r"^[A-Za-z_$][\w$]*$")


class _StatementCollector:
    def __init__(self) -> None:
        self.statements: list[tuple[str, str]] = []
        self._registered: set[str] = set()

    def register(self, stmt_id: str, text: str) -> None:
        if stmt_id in self._registered:
            return
        self._registered.add(stmt_id)
        self.statements.append((stmt_id, text))

    def has(self, stmt_id: str) -> bool:
        return stmt_id in self._registered


def _operand(node: dict[str, Any], min_prec: int, calls: dict[str, Any]) -> str:
    inner = serialize_ast_node(node, calls)
    k = node.get("k")
    if k == "Ternary":
        prec = 1
    elif k == "BinOp":
        prec = _PRECEDENCE.get(node.get("op", ""), 0)
    elif k == "UnaryOp":
        prec = 8
    else:
        prec = 10
    return f"({inner})" if prec < min_prec else inner


def serialize_ast_node(node: dict[str, Any], calls: dict[str, Any]) -> str:
    """Serialize an ASTNode back into OpenUI Lang expression syntax."""
    k = node.get("k")
    if k == "Str":
        return json.dumps(node["v"], ensure_ascii=False)
    if k == "Num":
        return js_to_string(node["v"])
    if k == "Bool":
        return "true" if node["v"] else "false"
    if k == "Null":
        return "null"
    if k in ("Ph", "StateRef", "RuntimeRef", "Ref"):
        return str(node["n"])
    if k == "Arr":
        return "[" + ", ".join(serialize_ast_node(el, calls) for el in node.get("els", ())) + "]"
    if k == "Obj":
        parts = []
        for ek, ev in node.get("entries", ()):
            key_str = ek if _IDENT_KEY_RE.match(ek) else json.dumps(ek, ensure_ascii=False)
            parts.append(f"{key_str}: {serialize_ast_node(ev, calls)}")
        return "{" + ", ".join(parts) + "}"
    if k == "BinOp":
        op = node["op"]
        prec = _PRECEDENCE.get(op, 0)
        return f"{_operand(node['left'], prec, calls)} {op} {_operand(node['right'], prec + 1, calls)}"
    if k == "UnaryOp":
        return f"{node['op']}{_operand(node['operand'], 8, calls)}"
    if k == "Ternary":
        return (
            f"{_operand(node['cond'], 2, calls)} ? "
            f"{_operand(node['then'], 2, calls)} : "
            f"{_operand(node['else'], 2, calls)}"
        )
    if k == "Member":
        return f"{_operand(node['obj'], 9, calls)}.{node['field']}"
    if k == "Index":
        return f"{_operand(node['obj'], 9, calls)}[{serialize_ast_node(node['index'], calls)}]"
    if k == "Assign":
        return f"{node['target']} = {serialize_ast_node(node['value'], calls)}"
    if k == "Comp":
        args_str = ", ".join(serialize_ast_node(a, calls) for a in node.get("args", ()))
        name = node["name"]
        if name in calls and name != "Action":
            return f"@{name}({args_str})"
        return f"{name}({args_str})"
    return "null"


def _serialize_action_plan(plan: dict[str, Any], param_map: dict[str, Any], collector: _StatementCollector) -> str:
    calls = get_call_defs(param_map)
    steps = plan.get("steps", [])
    step_strs: list[str] = []
    for s in steps:
        stype = s.get("type")
        if stype == "continue_conversation":
            msg = _serialize_value(s.get("message", ""), param_map, collector)
            if "context" in s and s["context"] is not None:
                ctx_str = _serialize_value(s["context"], param_map, collector)
                step_strs.append(f"@ToAssistant({msg}, {ctx_str})")
            else:
                step_strs.append(f"@ToAssistant({msg})")
        elif stype == "open_url":
            step_strs.append(f"@OpenUrl({_serialize_value(s.get('url', ''), param_map, collector)})")
        elif stype == "set":
            target = s.get("target", "$x")
            val_ast = s.get("valueAST")
            v_str = serialize_ast_node(val_ast, calls) if is_ast_node(val_ast) else "null"
            step_strs.append(f"@Set({target}, {v_str})")
        elif stype == "reset":
            targets = ", ".join(s.get("targets") or [])
            step_strs.append(f"@Reset({targets})")
        elif stype == "run":
            step_strs.append(f"@Run({s.get('statementId', '')})")
        elif stype == "custom_action":
            aname = s.get("name", "")
            act_def = calls.get(aname)
            pdict = s.get("params") or {}
            if act_def:
                arg_vals = [_serialize_value(pdict.get(p["name"]), param_map, collector) for p in act_def["params"]]
            else:
                arg_vals = [_serialize_value(v, param_map, collector) for v in pdict.values()]
            step_strs.append(f"@{aname}({', '.join(arg_vals)})")
    if len(step_strs) == 1:
        return step_strs[0]
    return f"Action([{', '.join(step_strs)}])"


def _serialize_value(value: Any, param_map: dict[str, Any], collector: _StatementCollector) -> str:
    if value is None or value is UNSET:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return js_to_string(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if is_element_node(value):
        return _serialize_element_value(value, param_map, collector)
    if is_binding(value):
        target = value["$binding"]
        expr = value.get("expr")
        if is_ast_node(expr) and not (expr.get("k") == "StateRef" and expr.get("n") == "$value"):
            return f"{target} = {serialize_ast_node(expr, get_call_defs(param_map))}"
        return str(target)
    if isinstance(value, dict) and value.get("__reactive") == "assign":
        return str(value.get("target", "null"))
    if is_action_plan(value):
        return _serialize_action_plan(value, param_map, collector)
    if is_ast_node(value):
        return serialize_ast_node(value, get_call_defs(param_map))
    if isinstance(value, list):
        return "[" + ", ".join(_serialize_value(el, param_map, collector) for el in value) + "]"
    if isinstance(value, dict):
        entries = [
            f"{k if _IDENT_KEY_RE.match(str(k)) else json.dumps(str(k), ensure_ascii=False)}: {_serialize_value(v, param_map, collector)}"
            for k, v in value.items()
        ]
        return "{" + ", ".join(entries) + "}"
    return "null"


def _serialize_element_value(
    node: dict[str, Any],
    param_map: dict[str, Any],
    collector: _StatementCollector,
) -> str:
    stmt_id = node.get("statementId")
    if stmt_id:
        if not collector.has(stmt_id):
            expr = _serialize_element_expr(node, param_map, collector)
            collector.register(stmt_id, f"{stmt_id} = {expr}")
        return str(stmt_id)
    return _serialize_element_expr(node, param_map, collector)


def _serialize_element_expr(
    node: dict[str, Any],
    param_map: dict[str, Any],
    collector: _StatementCollector,
) -> str:
    type_name = node["typeName"]
    comp_def = param_map.get(type_name) if not type_name.startswith("_") else None
    props = node.get("props") or {}

    if comp_def is not None:
        params: list[dict[str, Any]] = comp_def["params"]
        args = [_serialize_value(props.get(p["name"]), param_map, collector) for p in params]
        while args:
            if args[-1] != "null":
                break
            param = params[len(args) - 1]
            if param.get("required"):
                break
            args.pop()
        return f"{type_name}({', '.join(args)})"

    fallback_args = [_serialize_value(v, param_map, collector) for v in props.values()]
    return f"{type_name}({', '.join(fallback_args)})"


def json_to_openui(
    element_node: dict[str, Any],
    library: Any,
    state_declarations: dict[str, Any] | None = None,
) -> str:
    """Serialize an ElementNode tree back into OpenUI Lang source text (spec section 9.2)."""
    schema, _ = resolve_schema_and_root(library)
    param_map = compile_schema(schema)
    collector = _StatementCollector()

    root_expr = _serialize_element_expr(element_node, param_map, collector)
    root_id = element_node.get("statementId") or "root"

    lines: list[str] = [f"{root_id} = {root_expr}"]
    for stmt_id, stmt_text in collector.statements:
        if stmt_id == root_id:
            continue
        lines.append(stmt_text)

    if state_declarations:
        decls = (
            state_declarations["stateDeclarations"]
            if "stateDeclarations" in state_declarations
            and isinstance(state_declarations["stateDeclarations"], dict)
            and not any(k.startswith("$") for k in state_declarations.keys())
            else state_declarations
        )
        for name, val in decls.items():
            if val is None:
                continue
            lines.append(f"{name} = {_serialize_value(val, param_map, collector)}")

    return "\n".join(lines)
