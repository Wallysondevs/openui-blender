"""Schema-aware materialization — single-pass lowering (port of materialize.ts)."""

from __future__ import annotations

from typing import Any, Callable

from .builtins import RESERVED_CALLS, get_call_defs, is_reserved_call
from .types import (
    INVALID,
    UNSET,
    is_ast_node,
    is_element_node,
    is_runtime_expr,
    literal_value,
    to_literal_ast,
)
from .validation import (
    build_params_signature,
    push_validation_issue,
    resolve_invalid_value,
    validate_schema_value,
)


def contains_dynamic_value(v: Any) -> bool:
    """Recursively check if a prop value contains any AST nodes needing runtime evaluation."""
    if v is None or not isinstance(v, (dict, list)):
        return False
    if is_ast_node(v):
        return True
    if isinstance(v, list):
        return any(contains_dynamic_value(item) for item in v)
    if is_element_node(v):
        hdp = v.get("hasDynamicProps")
        if hdp is not None:
            return bool(hdp)
        return any(contains_dynamic_value(pv) for pv in v["props"].values())
    if isinstance(v.get("steps"), list):
        return True
    return any(contains_dynamic_value(pv) for pv in v.values())


def with_statement_id(el: dict[str, Any], stmt_id: str) -> dict[str, Any]:
    """Tag an ElementNode with its statementId, copying if already tagged with another alias."""
    existing = el.get("statementId")
    if existing is None or existing == stmt_id:
        el["statementId"] = stmt_id
        return el
    copied = dict(el)
    copied["statementId"] = stmt_id
    return copied


def with_statement(ctx: dict[str, Any], stmt_id: str, fn: Callable[[], Any]) -> Any:
    prev = ctx.get("currentStatementId")
    ctx["currentStatementId"] = stmt_id
    try:
        return fn()
    finally:
        ctx["currentStatementId"] = prev


def _resolve_ref(name: str, ctx: dict[str, Any], mode: str) -> Any:
    visited: set[str] = ctx["visited"]
    syms: dict[str, dict[str, Any]] = ctx["syms"]
    if name in visited or name not in syms:
        ctx["unres"].append(name)
        return {"k": "Ph", "n": name} if mode == "expr" else None

    target = syms[name]
    unreached = ctx.get("unreached")
    if unreached is not None:
        unreached.discard(name)

    if target.get("k") == "Comp" and is_reserved_call(target["name"]):
        ref_type = "mutation" if target["name"] == RESERVED_CALLS["Mutation"] else "query"
        return {"k": "RuntimeRef", "n": name, "refType": ref_type}

    memo_key = f"{mode}:{name}"
    memo: dict[str, Any] = ctx.setdefault("memo", {})
    if memo_key in memo:
        return memo[memo_key]

    visited.add(name)
    try:
        def _run() -> Any:
            unres_before = len(ctx["unres"])
            val = materialize_value(target, ctx) if mode == "value" else materialize_expr(target, ctx)
            if mode == "value" and is_element_node(val):
                val = with_statement_id(val, name)
            if len(ctx["unres"]) == unres_before:
                memo[memo_key] = val
            return val

        return with_statement(ctx, name, _run)
    finally:
        visited.discard(name)


def _is_runtime_call(name: str, ctx: dict[str, Any]) -> bool:
    return name in get_call_defs(ctx.get("cat")) or is_reserved_call(name)


def name_args(args: list[dict[str, Any]], params: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    named: dict[str, dict[str, Any]] = {}
    limit = min(len(params), len(args))
    for i in range(limit):
        named[params[i]["name"]] = args[i]
    return named


def map_call_args(
    name: str,
    args: list[dict[str, Any]],
    call_def: dict[str, Any],
    ctx: dict[str, Any],
) -> dict[str, dict[str, Any]] | None:
    params: list[dict[str, Any]] = call_def["params"]
    if len(args) > len(params):
        push_validation_issue(
            ctx,
            name,
            "",
            {"code": "excess-args", "declared": len(params), "got": len(args)},
        )
    mapped = name_args(args, params)
    invalid = False
    errors_before = len(ctx["errors"])

    for p in params:
        pname = p["name"]
        arg = mapped.get(pname)
        if arg is not None:
            is_lit, lit_val = literal_value(arg)
        else:
            is_lit, lit_val = True, UNSET
        if not is_lit:
            continue
        if lit_val is None or lit_val is UNSET:
            if not p.get("required") or p.get("defaultValue", UNSET) is not UNSET:
                continue
            push_validation_issue(
                ctx,
                name,
                f"/{pname}",
                {
                    "code": "null-required" if arg is not None else "missing-required",
                    "signature": build_params_signature(name, params),
                },
            )
            invalid = True
            continue
        nxt = validate_schema_value(lit_val, p.get("schema"), name, f"/{pname}", ctx)
        if nxt is INVALID:
            nxt = resolve_invalid_value(bool(p.get("required")), p.get("defaultValue", UNSET))
        if nxt is INVALID:
            invalid = True
        elif nxt is UNSET:
            mapped.pop(pname, None)
        elif nxt is not lit_val:
            mapped[pname] = to_literal_ast(nxt)

    if call_def.get("kind") == "action" and len(ctx["errors"]) > errors_before:
        invalid = True
    return None if invalid else mapped


def _materialize_call(
    node: dict[str, Any],
    ctx: dict[str, Any],
    materialize_arg: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    args = [materialize_arg(a) for a in node.get("args", ())]
    call_def = get_call_defs(ctx.get("cat")).get(node["name"])
    if not call_def or call_def.get("lazy"):
        return {**node, "args": args}
    mapped = (
        name_args(args, call_def["params"])
        if call_def.get("builtin")
        else map_call_args(node["name"], args, call_def, ctx)
    )
    if mapped is not None:
        return {**node, "args": args, "mappedProps": mapped}
    if call_def.get("kind") == "action":
        return {"k": "Comp", "name": "Action", "args": [{"k": "Arr", "els": []}]}
    return {"k": "Null"}


def _materialize_lazy_builtin(
    node: dict[str, Any],
    ctx: dict[str, Any],
    scoped_refs: set[str],
) -> dict[str, Any] | None:
    call_def = get_call_defs(ctx.get("cat")).get(node["name"])
    args = node.get("args", ())
    if not call_def or call_def.get("kind") != "function" or not call_def.get("lazy") or len(args) < 3:
        return None
    var_arg = args[1]
    var_name = (
        var_arg["n"]
        if var_arg.get("k") == "Ref"
        else (var_arg["v"] if var_arg.get("k") == "Str" else None)
    )
    if not var_name:
        return None
    next_scoped = set(scoped_refs)
    next_scoped.add(var_name)
    recursed = [
        a if i == 1 else _materialize_expr_internal(a, ctx, next_scoped)
        for i, a in enumerate(args)
    ]
    return {**node, "args": recursed}


def _available_components(cat: dict[str, Any] | None) -> list[str]:
    if not cat:
        return []
    return [k for k in cat.keys() if not k.startswith("_")]


def _materialize_expr_internal(
    node: dict[str, Any],
    ctx: dict[str, Any],
    scoped_refs: set[str],
) -> dict[str, Any]:
    k = node.get("k")
    if k == "Ref":
        return node if node["n"] in scoped_refs else _resolve_ref(node["n"], ctx, "expr")
    if k == "Ph":
        return node
    if k == "Comp":
        name = node["name"]
        if node.get("fn") and not _is_runtime_call(name, ctx):
            push_validation_issue(ctx, name, "", {"code": "unknown-function"})
            return {"k": "Null"}
        lazy = _materialize_lazy_builtin(node, ctx, scoped_refs)
        if lazy is not None:
            return lazy
        if _is_runtime_call(name, ctx):
            return _materialize_call(
                node, ctx, lambda a: _materialize_expr_internal(a, ctx, scoped_refs)
            )
        recursed_args = [_materialize_expr_internal(a, ctx, scoped_refs) for a in node.get("args", ())]
        cat = ctx.get("cat") or {}
        comp_def = cat.get(name) if not name.startswith("_") else None
        if comp_def is not None:
            mapped_props: dict[str, dict[str, Any]] = {}
            params = comp_def["params"]
            for i in range(min(len(params), len(recursed_args))):
                mapped_props[params[i]["name"]] = recursed_args[i]
            return {**node, "args": recursed_args, "mappedProps": mapped_props}
        push_validation_issue(
            ctx,
            name,
            "",
            {"code": "unknown-component", "available": _available_components(cat)},
        )
        return {**node, "args": recursed_args}

    if k == "Arr":
        return {
            **node,
            "els": [_materialize_expr_internal(e, ctx, scoped_refs) for e in node.get("els", ())],
        }
    if k == "Obj":
        return {
            **node,
            "entries": [
                (ek, _materialize_expr_internal(ev, ctx, scoped_refs))
                for ek, ev in node.get("entries", ())
            ],
        }
    if k == "BinOp":
        return {
            **node,
            "left": _materialize_expr_internal(node["left"], ctx, scoped_refs),
            "right": _materialize_expr_internal(node["right"], ctx, scoped_refs),
        }
    if k == "UnaryOp":
        return {**node, "operand": _materialize_expr_internal(node["operand"], ctx, scoped_refs)}
    if k == "Ternary":
        return {
            **node,
            "cond": _materialize_expr_internal(node["cond"], ctx, scoped_refs),
            "then": _materialize_expr_internal(node["then"], ctx, scoped_refs),
            "else": _materialize_expr_internal(node["else"], ctx, scoped_refs),
        }
    if k == "Member":
        return {**node, "obj": _materialize_expr_internal(node["obj"], ctx, scoped_refs)}
    if k == "Index":
        return {
            **node,
            "obj": _materialize_expr_internal(node["obj"], ctx, scoped_refs),
            "index": _materialize_expr_internal(node["index"], ctx, scoped_refs),
        }
    if k == "Assign":
        return {**node, "value": _materialize_expr_internal(node["value"], ctx, scoped_refs)}
    return node


def materialize_expr(node: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    """Normalize an AST node for runtime evaluation."""
    return _materialize_expr_internal(node, ctx, set())


def materialize_value(node: dict[str, Any], ctx: dict[str, Any]) -> Any:
    """Schema-aware materialization of a value-position AST node."""
    k = node.get("k")
    if k == "Ref":
        return _resolve_ref(node["n"], ctx, "value")
    if k in ("Str", "Num", "Bool"):
        return node["v"]
    if k in ("Null", "Ph"):
        return None
    if k == "Arr":
        items: list[Any] = []
        for e in node.get("els", ()):
            if e.get("k") == "Ph":
                continue
            val = materialize_value(e, ctx)
            if val is None and e.get("k") in ("Comp", "Ref"):
                continue
            items.append(val)
        return items
    if k == "Obj":
        return {ek: materialize_value(ev, ctx) for ek, ev in node.get("entries", ())}

    if k == "Comp":
        name = node["name"]
        args = node.get("args", ())

        if node.get("fn") and not _is_runtime_call(name, ctx):
            push_validation_issue(ctx, name, "", {"code": "unknown-function"})
            return None

        if is_reserved_call(name):
            push_validation_issue(ctx, name, "", {"code": "inline-reserved"})
            return None

        if _is_runtime_call(name, ctx):
            lazy = _materialize_lazy_builtin(node, ctx, set())
            if lazy is not None:
                return lazy
            return _materialize_call(node, ctx, lambda a: materialize_expr(a, ctx))

        cat = ctx.get("cat") or {}
        comp_def = cat.get(name) if not name.startswith("_") else None
        props: dict[str, Any] = {}

        if comp_def is not None:
            drop_component = False
            params: list[dict[str, Any]] = comp_def["params"]
            for i in range(min(len(params), len(args))):
                param = params[i]
                pname = param["name"]
                val = materialize_value(args[i], ctx)
                props[pname] = val
                pschema = param.get("schema")
                if pschema is None:
                    continue
                nxt = validate_schema_value(val, pschema, name, f"/{pname}", ctx)
                if nxt is INVALID:
                    nxt = resolve_invalid_value(
                        bool(param.get("required")), param.get("defaultValue", UNSET)
                    )
                    if nxt is INVALID:
                        drop_component = True
                    elif nxt is UNSET:
                        props.pop(pname, None)
                if nxt is not INVALID and nxt is not UNSET:
                    props[pname] = nxt

            if len(args) > len(params):
                push_validation_issue(
                    ctx,
                    name,
                    "",
                    {"code": "excess-args", "declared": len(params), "got": len(args)},
                )

            missing_req = [
                p for p in params if p.get("required") and (p["name"] not in props or props[p["name"]] is None)
            ]
            if missing_req:
                still_invalid: list[dict[str, Any]] = []
                for p in missing_req:
                    dv = p.get("defaultValue", UNSET)
                    if dv is not UNSET:
                        props[p["name"]] = dv
                    else:
                        still_invalid.append(p)
                if still_invalid:
                    sig = build_params_signature(name, params)
                    for p in still_invalid:
                        push_validation_issue(
                            ctx,
                            name,
                            f"/{p['name']}",
                            {
                                "code": "null-required" if p["name"] in props else "missing-required",
                                "signature": sig,
                            },
                        )
                    return None

            if drop_component:
                return None
        else:
            push_validation_issue(
                ctx,
                name,
                "",
                {"code": "unknown-component", "available": _available_components(cat)},
            )
            return None

        has_dynamic = any(contains_dynamic_value(pv) for pv in props.values())
        el: dict[str, Any] = {
            "type": "element",
            "typeName": name,
            "props": props,
            "partial": bool(ctx.get("partial", False)),
            "hasDynamicProps": has_dynamic,
        }
        if "componentId" in node:
            el["componentId"] = node["componentId"]
        return el

    if is_runtime_expr(node):
        return materialize_expr(node, ctx)
    return node
