"""Runtime AST & ElementNode tree evaluator for OpenUI Lang 1.0."""

from __future__ import annotations

from typing import Any, Callable

from .builtins import (
    ACTION_STEPS,
    BUILTIN_CALLS,
    BUILTIN_STEPS,
    BUILTINS,
    is_step,
    js_get_prop,
)
from .materialize import name_args
from .types import (
    INVALID,
    UNSET,
    CustomStepDict,
    is_action_plan,
    is_ast_node,
    is_binding,
    is_element_node,
    js_loose_equal,
    js_to_number,
    js_to_string,
    js_truthy,
    normalize_number,
    to_literal_ast,
)
from .validation import get_schema_default_value, validate_schema_value


def _ctx_get_state(ctx: dict[str, Any], name: str) -> Any:
    extra = ctx.get("extraScope")
    if isinstance(extra, dict) and name in extra:
        return extra[name]
    fn = ctx.get("getState")
    return fn(name) if fn else None


def _ctx_resolve_ref(ctx: dict[str, Any], name: str) -> Any:
    fn = ctx.get("resolveRef")
    return fn(name) if fn else None


def _is_prop_bindable(library: Any, comp_name: str, prop_name: str) -> bool:
    if library is None:
        return False
    if hasattr(library, "is_prop_bindable"):
        return bool(library.is_prop_bindable(comp_name, prop_name))
    return False


def own_steps(plan: dict[str, Any]) -> dict[str, Any]:
    """Filter out spoofed `custom_action` steps that did not originate from real `@Action` calls."""
    steps = plan.get("steps") or []

    def _is_own(s: Any) -> bool:
        if not isinstance(s, dict):
            return False
        if s.get("type") == "custom_action":
            return isinstance(s, CustomStepDict)
        return True

    if all(_is_own(s) for s in steps):
        return plan
    return {**plan, "steps": [s for s in steps if _is_own(s)]}


def _flatten_plans(values: list[Any]) -> dict[str, Any]:
    steps: list[dict[str, Any]] = []
    for v in values:
        if is_action_plan(v):
            steps.extend(v["steps"])
        elif isinstance(v, dict) and "type" in v:
            steps.append(v)
    return own_steps({"steps": steps})


def _evaluate_args(
    node: dict[str, Any],
    context: dict[str, Any],
    params: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if params is None:
        cdef = BUILTIN_CALLS.get(node["name"])
        params = cdef["params"] if cdef else []
    named = node.get("mappedProps") or name_args(node.get("args", []), params)
    return {k: evaluate(v, context) for k, v in named.items()}


def _call_args(
    node: dict[str, Any],
    context: dict[str, Any],
    params_schema: dict[str, Any],
) -> dict[str, Any]:
    props = params_schema.get("properties") if isinstance(params_schema.get("properties"), dict) else {}
    req = params_schema.get("required") if isinstance(params_schema.get("required"), list) else []
    names = [{"name": k, "required": False} for k in props.keys()]
    evaluated = _evaluate_args(node, context, names)
    for k in list(evaluated.keys()):
        if evaluated[k] is None and k not in req:
            del evaluated[k]
    for k, pschema in props.items():
        if k not in evaluated and k not in req:
            dv = get_schema_default_value(pschema)
            if dv is not UNSET:
                evaluated[k] = dv
    return evaluated


def _misses_required(args: dict[str, Any], params_schema: dict[str, Any]) -> bool:
    req = params_schema.get("required") or []
    props = params_schema.get("properties") or {}
    for key in req:
        if args.get(key) is None and get_schema_default_value(props.get(key)) is UNSET:
            return True
    return False


def _check_value(
    value: Any,
    schema: Any,
    name: str,
    path: str,
    context: dict[str, Any],
    strict: bool = False,
) -> Any:
    vctx: dict[str, Any] = {"errors": [], "partial": False}
    checked = validate_schema_value(value, schema, name, path, vctx)
    report = context.get("reportError")
    if report:
        for e in vctx["errors"]:
            report(f"@{name}: {e['message']}")
    if strict and vctx["errors"]:
        return INVALID
    return checked


def _call_function(
    name: str,
    fn_def: dict[str, Any],
    node: dict[str, Any],
    context: dict[str, Any],
) -> Any:
    params_schema = fn_def.get("params") or {}
    raw = _call_args(node, context, params_schema)
    if _misses_required(raw, params_schema):
        return None
    checked_args = _check_value(raw, params_schema, name, "", context)
    if checked_args is INVALID:
        return None
    fn = fn_def.get("fn")
    if fn is None:
        return None
    try:
        result = fn(checked_args)
    except Exception as exc:
        report = context.get("reportError")
        if report:
            report(f"@{name} threw: {exc}")
        return None
    returns_schema = fn_def.get("returns")
    if not returns_schema:
        return result
    checked_ret = _check_value(result, returns_schema, name, "/returns", context)
    if checked_ret is INVALID:
        return None
    return None if checked_ret is UNSET else checked_ret


def _evaluate_lazy_step(name: str, args: list[dict[str, Any]]) -> dict[str, Any] | None:
    if name == "Run":
        ref_node = args[0] if args else None
        if not isinstance(ref_node, dict) or ref_node.get("k") != "RuntimeRef":
            return None
        return {
            "type": ACTION_STEPS["Run"],
            "statementId": ref_node["n"],
            "refType": ref_node["refType"],
        }
    if name == "Set":
        if len(args) < 2 or args[0].get("k") != "StateRef":
            return None
        return {
            "type": ACTION_STEPS["Set"],
            "target": args[0]["n"],
            "valueAST": args[1],
        }
    if name == "Reset":
        targets = [a["n"] for a in args if isinstance(a, dict) and a.get("k") == "StateRef"]
        if not targets:
            return None
        return {
            "type": ACTION_STEPS["Reset"],
            "targets": targets,
        }
    return None


def _evaluate_action_call(node: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    name = node["name"]
    args = node.get("args", [])
    if name == "Action":
        lst = evaluate(args[0], context) if args else []
        return _flatten_plans(lst if isinstance(lst, list) else [])
    step_def = BUILTIN_STEPS[name]
    step = (
        step_def["step"](_evaluate_args(node, context))
        if "step" in step_def
        else _evaluate_lazy_step(name, args)
    )
    return {"steps": [step] if step is not None else []}


def _substitute_ref(node: dict[str, Any], var_name: str, value: Any) -> dict[str, Any]:
    k = node.get("k")
    if k == "Ref":
        return to_literal_ast(value) if node["n"] == var_name else node
    if k == "Member":
        obj = node["obj"]
        if is_ast_node(obj):
            sub_obj = _substitute_ref(obj, var_name, value)
            if sub_obj.get("k") == "Obj":
                for ek, ev in sub_obj.get("entries", ()):
                    if ek == node["field"]:
                        return ev
            return {**node, "obj": sub_obj}
        return node
    if k == "Index":
        return {
            **node,
            "obj": _substitute_ref(node["obj"], var_name, value) if is_ast_node(node["obj"]) else node["obj"],
            "index": _substitute_ref(node["index"], var_name, value) if is_ast_node(node["index"]) else node["index"],
        }
    if k == "BinOp":
        return {
            **node,
            "left": _substitute_ref(node["left"], var_name, value),
            "right": _substitute_ref(node["right"], var_name, value),
        }
    if k == "UnaryOp":
        return {**node, "operand": _substitute_ref(node["operand"], var_name, value)}
    if k == "Ternary":
        return {
            **node,
            "cond": _substitute_ref(node["cond"], var_name, value),
            "then": _substitute_ref(node["then"], var_name, value),
            "else": _substitute_ref(node["else"], var_name, value),
        }
    if k == "Arr":
        return {**node, "els": [_substitute_ref(e, var_name, value) for e in node.get("els", ())]}
    if k == "Obj":
        return {
            **node,
            "entries": [(ek, _substitute_ref(ev, var_name, value)) for ek, ev in node.get("entries", ())],
        }
    if k == "Comp":
        res = {**node, "args": [_substitute_ref(a, var_name, value) for a in node.get("args", ())]}
        if node.get("mappedProps"):
            res["mappedProps"] = {
                mk: _substitute_ref(mv, var_name, value) for mk, mv in node["mappedProps"].items()
            }
        return res
    if k == "Assign":
        return {**node, "value": _substitute_ref(node["value"], var_name, value)}
    return node


def _evaluate_lazy_builtin(
    name: str,
    args: list[dict[str, Any]],
    context: dict[str, Any],
    library: Any = None,
) -> Any:
    if name == "Each":
        if len(args) < 3:
            return []
        arr = evaluate(args[0], context)
        if not isinstance(arr, list):
            return []
        var_name = (
            args[1]["n"]
            if args[1].get("k") == "Ref"
            else (args[1]["v"] if args[1].get("k") == "Str" else None)
        )
        if not var_name:
            return []
        template = args[2]
        out: list[Any] = []
        for item in arr:
            substituted = _substitute_ref(template, var_name, item)
            child_ctx = {
                **context,
                "resolveRef": lambda rname, _vn=var_name, _it=item: (
                    _it if rname == _vn else _ctx_resolve_ref(context, rname)
                ),
            }
            res = evaluate(substituted, child_ctx, library)
            if library is not None and is_element_node(res):
                res = _evaluate_element_inline(res, child_ctx, library)
            out.append(res)
        return out
    return None


def evaluate(
    node: dict[str, Any],
    context: dict[str, Any],
    library: Any = None,
) -> Any:
    """Evaluate an OpenUI Lang AST node into a concrete runtime value."""
    k = node.get("k")
    if k in ("Str", "Num", "Bool"):
        return node["v"]
    if k in ("Null", "Ph"):
        return None
    if k == "StateRef":
        return _ctx_get_state(context, node["n"])
    if k in ("Ref", "RuntimeRef"):
        return _ctx_resolve_ref(context, node["n"])
    if k == "Arr":
        return [evaluate(el, context) for el in node.get("els", ())]
    if k == "Obj":
        return {ek: evaluate(ev, context) for ek, ev in node.get("entries", ())}

    if k == "Comp":
        name = node["name"]
        builtin = BUILTINS.get(name)
        if builtin is not None:
            if builtin.get("lazy"):
                return _evaluate_lazy_builtin(name, node.get("args", []), context, library)
            return builtin["fn"](_evaluate_args(node, context))

        if is_step(name):
            return _evaluate_action_call(node, context)

        fns = context.get("functions")
        if isinstance(fns, dict) and name in fns:
            return _call_function(name, fns[name], node, context)

        acts = context.get("actions")
        if isinstance(acts, dict) and name in acts:
            act_def = acts[name]
            p_schema = act_def.get("params") or {}
            raw_args = _call_args(node, context, p_schema)
            if _misses_required(raw_args, p_schema):
                return {"steps": []}
            checked_params = _check_value(raw_args, p_schema, name, "", context, strict=True)
            if checked_params is INVALID:
                return {"steps": []}
            step = CustomStepDict(
                {
                    "type": "custom_action",
                    "name": name,
                    "params": checked_params,
                }
            )
            return {"steps": [step]}

        mapped = node.get("mappedProps")
        if isinstance(mapped, dict):
            props: dict[str, Any] = {}
            for pkey, pval in mapped.items():
                bindable = _is_prop_bindable(library, name, pkey)
                if is_ast_node(pval) and pval.get("k") == "StateRef" and bindable:
                    props[pkey] = {"$binding": pval["n"]}
                elif is_ast_node(pval) and pval.get("k") == "StateRef":
                    props[pkey] = _ctx_get_state(context, pval["n"]) if library is not None else pval
                else:
                    props[pkey] = evaluate(pval, context, library)
            result: dict[str, Any] = {
                "type": "element",
                "typeName": name,
                "props": props,
                "partial": False,
                "hasDynamicProps": True,
            }
            if "componentId" in node:
                result["componentId"] = node["componentId"]
            if library is not None:
                for pkey, pval in list(props.items()):
                    if is_element_node(pval):
                        props[pkey] = _evaluate_element_inline(pval, context, library)
                    elif isinstance(pval, list):
                        props[pkey] = [
                            _evaluate_element_inline(it, context, library)
                            if is_element_node(it)
                            else it
                            for it in pval
                        ]
            return result
        return None

    if k == "BinOp":
        op = node["op"]
        if op == "&&":
            left = evaluate(node["left"], context)
            return evaluate(node["right"], context) if js_truthy(left) else left
        if op == "||":
            left = evaluate(node["left"], context)
            return left if js_truthy(left) else evaluate(node["right"], context)

        left = evaluate(node["left"], context)
        right = evaluate(node["right"], context)

        if op == "+":
            if isinstance(left, str) or isinstance(right, str):
                return js_to_string(left) + js_to_string(right)
            return normalize_number(js_to_number(left) + js_to_number(right))
        if op == "-":
            return normalize_number(js_to_number(left) - js_to_number(right))
        if op == "*":
            return normalize_number(js_to_number(left) * js_to_number(right))
        if op == "/":
            rnum = js_to_number(right)
            return 0 if rnum == 0 else normalize_number(js_to_number(left) / rnum)
        if op == "%":
            rnum = js_to_number(right)
            if rnum == 0:
                return 0
            # Match JS remainder sign semantics (fmod sign matches dividend, not Python % sign of divisor)
            lnum = js_to_number(left)
            if isinstance(lnum, int) and isinstance(rnum, int) and (lnum >= 0 and rnum > 0):
                return lnum % rnum
            import math as _math

            return normalize_number(_math.fmod(lnum, rnum))
        if op == "==":
            return js_loose_equal(left, right)
        if op == "!=":
            return not js_loose_equal(left, right)
        if op == ">":
            return js_to_number(left) > js_to_number(right)
        if op == "<":
            return js_to_number(left) < js_to_number(right)
        if op == ">=":
            return js_to_number(left) >= js_to_number(right)
        if op == "<=":
            return js_to_number(left) <= js_to_number(right)
        return None

    if k == "UnaryOp":
        op = node["op"]
        if op == "!":
            return not js_truthy(evaluate(node["operand"], context))
        if op == "-":
            return normalize_number(-js_to_number(evaluate(node["operand"], context)))
        return None

    if k == "Ternary":
        cond = evaluate(node["cond"], context)
        return evaluate(node["then"] if js_truthy(cond) else node["else"], context, library)

    if k == "Member":
        obj = evaluate(node["obj"], context)
        if obj is None:
            return None
        field = node["field"]
        if isinstance(obj, list):
            if field == "length":
                return len(obj)
            return [js_get_prop(item, field) for item in obj]
        return js_get_prop(obj, field)

    if k == "Index":
        obj = evaluate(node["obj"], context)
        idx = evaluate(node["index"], context)
        if obj is None or idx is None:
            return None
        if isinstance(obj, list):
            num_idx = js_to_number(idx)
            if isinstance(num_idx, int) and 0 <= num_idx < len(obj):
                return obj[num_idx]
            return None
        return js_get_prop(obj, js_to_string(idx))

    if k == "Assign":
        return {"$binding": node["target"], "expr": node["value"]}

    return None


def evaluate_prop_core(
    value: Any,
    context: dict[str, Any],
    library: Any,
    bindable: bool,
    recurse_element: Callable[[dict[str, Any]], dict[str, Any]],
    recurse_prop: Callable[[Any, bool], Any],
) -> Any:
    """Shared prop evaluation core (port of evaluate-prop.ts)."""
    res = _evaluate_prop_value(value, context, library, bindable, recurse_element, recurse_prop)
    return own_steps(res) if is_action_plan(res) else res


def _evaluate_prop_value(
    value: Any,
    context: dict[str, Any],
    library: Any,
    bindable: bool,
    recurse_element: Callable[[dict[str, Any]], dict[str, Any]],
    recurse_prop: Callable[[Any, bool], Any],
) -> Any:
    if value is None or not isinstance(value, (dict, list)):
        return value

    if is_binding(value):
        return value if bindable else _ctx_get_state(context, value["$binding"])

    if is_ast_node(value):
        if value.get("k") == "StateRef" and bindable:
            return {"$binding": value["n"]}
        result = evaluate(value, context, library)
        if is_element_node(result):
            return recurse_element(result)
        if isinstance(result, list):
            return [recurse_element(it) if is_element_node(it) else it for it in result]
        if is_binding(result) and not bindable:
            return _ctx_get_state(context, result["$binding"])
        return result

    if isinstance(value, list):
        return [recurse_prop(v, bindable) for v in value]

    if is_element_node(value):
        return recurse_element(value)

    if is_action_plan(value):
        return value

    # Plain dict: recurse if any nested dict/list exists
    if any(isinstance(v, (dict, list)) for v in value.values()):
        return {k: recurse_prop(v, bindable) for k, v in value.items()}
    return value


def _evaluate_element_inline(
    el: dict[str, Any],
    context: dict[str, Any],
    library: Any,
) -> dict[str, Any]:
    if el.get("hasDynamicProps") is False:
        return el
    type_name = el["typeName"]
    evaluated: dict[str, Any] = {}

    def _rec_el(child: dict[str, Any]) -> dict[str, Any]:
        return _evaluate_element_inline(child, context, library)

    def _rec_prop(val: Any, b: bool) -> Any:
        return evaluate_prop_core(val, context, library, b, _rec_el, _rec_prop)

    for pkey, pval in el["props"].items():
        b = _is_prop_bindable(library, type_name, pkey)
        evaluated[pkey] = _rec_prop(pval, b)
    return {**el, "props": evaluated}


def evaluate_element_props(
    el: dict[str, Any],
    eval_ctx: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate all dynamic props on an `ElementNode` tree, recording `runtime-error`s."""
    if el.get("hasDynamicProps") is False:
        return el

    library = eval_ctx.get("library")
    base_ctx = eval_ctx["ctx"]
    errors: list[dict[str, Any]] | None = eval_ctx.get("errors")
    type_name = el["typeName"]
    evaluated: dict[str, Any] = {}
    current_key = ""

    def _report(msg: str) -> None:
        if errors is not None:
            errors.append(
                {
                    "source": "runtime",
                    "code": "runtime-error",
                    "component": type_name,
                    "statementId": el.get("statementId"),
                    "message": f'Evaluating prop "{current_key}" on {type_name} failed: {msg}',
                    "hint": f'Check the expression used for prop "{current_key}"',
                }
            )

    prop_ctx = (
        {**base_ctx, "reportError": _report}
        if (base_ctx.get("functions") or base_ctx.get("actions"))
        else base_ctx
    )

    def _rec_el(child: dict[str, Any]) -> dict[str, Any]:
        return evaluate_element_props(child, eval_ctx)

    def _rec_prop(val: Any, b: bool) -> Any:
        return evaluate_prop_core(val, prop_ctx, library, b, _rec_el, _rec_prop)

    for pkey, pval in el["props"].items():
        current_key = pkey
        b = _is_prop_bindable(library, type_name, pkey)
        try:
            evaluated[pkey] = _rec_prop(pval, b)
        except Exception as exc:
            evaluated[pkey] = pval
            _report(str(exc))

    return {**el, "props": evaluated}


def evaluate_root(
    parse_result: dict[str, Any],
    eval_ctx: dict[str, Any],
) -> dict[str, Any] | None:
    """Evaluate `parse_result['root']` or dynamic `parse_result['rootExpression']`."""
    root = parse_result.get("root")
    if root is not None:
        return evaluate_element_props(root, eval_ctx)
    root_expr = parse_result.get("rootExpression")
    if root_expr is None:
        return None
    val = evaluate(root_expr, eval_ctx["ctx"], eval_ctx.get("library"))
    if is_element_node(val):
        return evaluate_element_props(val, eval_ctx)
    errors = eval_ctx.get("errors")
    if errors is not None:
        errors.append(
            {
                "source": "runtime",
                "code": "no-root",
                "statementId": "root",
                "message": "root does not evaluate to a component",
            }
        )
    return None
