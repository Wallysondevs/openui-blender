"""Schema validation, error enrichment, and form field validators for OpenUI Lang 1.0."""

from __future__ import annotations

import json
import math
import re
from typing import Any, Callable
from urllib.parse import urlparse

from .types import INVALID, UNSET, is_ast_node, is_element_node

# ─── Schema & value introspection ────────────────────────────────────────────

_SCALAR_TYPES = frozenset({"string", "number", "boolean"})
_REF_PATTERN = re.compile(r"^#/\$defs/(.+)$")


def js_type(value: Any) -> str:
    """Return JS `typeof` / `"array"` equivalent (handling Python `bool` before `int`)."""
    if value is None:
        return "object"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "object"


def _ref_name(s: dict[str, Any]) -> str | None:
    ref = s.get("$ref")
    if isinstance(ref, str):
        return ref.rsplit("/", 1)[-1]
    return None


def _is_composite_schema(s: dict[str, Any]) -> bool:
    return "$ref" in s or "anyOf" in s or "oneOf" in s or "allOf" in s


def get_scalar_type_info(s: dict[str, Any]) -> dict[str, Any]:
    if isinstance(s.get("enum"), list):
        return {"enumValues": s["enum"]}
    if "const" in s:
        return {"enumValues": [s["const"]]}
    t = s.get("type")
    if t == "string":
        return {"expectedType": "string"}
    if t in ("number", "integer"):
        return {"expectedType": "number"}
    if t == "boolean":
        return {"expectedType": "boolean"}
    return {}


def get_schema_default_value(prop: Any) -> Any:
    """Return the `default` from a JSON Schema dict, or `UNSET` if absent."""
    if isinstance(prop, dict) and "default" in prop:
        return prop["default"]
    return UNSET


def get_type_from_schema(prop: Any) -> str | None:
    if not isinstance(prop, dict):
        return None
    ref = _ref_name(prop)
    if ref:
        return ref
    leaf = get_scalar_type_info(prop)
    if "enumValues" in leaf:
        return "|".join(json.dumps(v) for v in leaf["enumValues"])
    if "expectedType" in leaf:
        return leaf["expectedType"]
    t = prop.get("type")
    return t if isinstance(t, str) else None


def build_params_signature(component: str, params: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for p in params:
        t = get_type_from_schema(p.get("schema"))
        marked = f"{p['name']}*" if p.get("required") else p["name"]
        parts.append(f"{marked}: {t}" if t else marked)
    return f"{component}({', '.join(parts)})"


def _check_type_mismatch(value: Any, info: dict[str, Any]) -> dict[str, str] | None:
    actual = js_type(value)
    if "enumValues" in info:
        if actual not in _SCALAR_TYPES:
            return None
        # Exact JS scalar match (avoid Python True == 1 and 1 == 1.0 confusion with bools)
        for ev in info["enumValues"]:
            if type(ev) is type(value) and ev == value:
                return None
            if (
                not isinstance(ev, bool)
                and not isinstance(value, bool)
                and isinstance(ev, (int, float))
                and isinstance(value, (int, float))
                and ev == value
            ):
                return None
        expected_list = ", ".join(json.dumps(v) for v in info["enumValues"])
        return {
            "expected": f"one of [{expected_list}]",
            "actual": json.dumps(value),
        }
    expected_type = info.get("expectedType")
    if expected_type and expected_type != actual:
        return {"expected": expected_type, "actual": actual}
    return None


def _validation_message(component: str, path: str, issue: dict[str, Any]) -> str:
    code = issue["code"]
    if code == "type-mismatch":
        return f'field "{path}" expects {issue["expected"]} but got {issue["actual"]}'
    if code == "missing-required":
        sig = f" — signature: {issue['signature']}" if issue.get("signature") else ""
        return f'missing required field "{path}"{sig}'
    if code == "null-required":
        sig = f" — signature: {issue['signature']}" if issue.get("signature") else ""
        return f'required field "{path}" cannot be null{sig}'
    if code == "unknown-component":
        avail = issue.get("available") or []
        suffix = f". Available components: {', '.join(avail)}" if avail else ""
        return f'Unknown component "{component}" — not found in catalog or builtins{suffix}'
    if code == "inline-reserved":
        return f"{component}() must be declared as a top-level statement, not used inline as a value"
    if code == "excess-args":
        declared = issue["declared"]
        got = issue["got"]
        return f"{component} takes {declared} arg(s), got {got} ({got - declared} excess dropped)"
    if code == "unknown-function":
        return f'Unknown function "@{component}": not a built-in or action step. The call evaluates to null'
    if code == "query-cycle":
        return (
            f"Queries {', '.join(issue['cycle'])} read each other's results, "
            "so none of them can run first. They do not run"
        )
    if code == "no-root":
        reason = issue.get("reason")
        if reason == "not-component":
            return "root does not evaluate to a component"
        if reason == "fallback":
            return f"No root statement. Rendering the first statement that calls the root component {component}"
        return (
            f"No root statement, and no statement calls the root component {component}"
            if component
            else "No root statement"
        )
    return code


def push_validation_issue(
    ctx: dict[str, Any],
    component: str,
    path: str,
    issue: dict[str, Any],
) -> None:
    err: dict[str, Any] = {
        "code": issue["code"],
        "component": component,
        "path": path,
        "message": _validation_message(component, path, issue),
        "statementId": ctx.get("currentStatementId"),
    }
    if issue["code"] == "no-root" and issue.get("reason") == "fallback":
        err["severity"] = "warning"
    ctx["errors"].append(err)


def resolve_invalid_value(required: bool, default_value: Any) -> Any:
    if default_value is not UNSET:
        return default_value
    return INVALID if required else UNSET


def _slot_ref_names(s: dict[str, Any]) -> list[str | None]:
    opts = s.get("anyOf") or s.get("oneOf") or [s]
    return [_ref_name(opt) if isinstance(opt, dict) else None for opt in opts]


def _is_only_component_slot(s: dict[str, Any], ctx: dict[str, Any]) -> bool:
    cat = ctx.get("cat") or {}
    names = _slot_ref_names(s)
    return len(names) > 0 and all(n is not None and n in cat and not n.startswith("_") for n in names)


def _validate_element_position(
    element: dict[str, Any],
    s: dict[str, Any],
    component: str,
    path: str,
    ctx: dict[str, Any],
) -> bool:
    if _is_composite_schema(s):
        return False
    if isinstance(s.get("type"), str) or isinstance(s.get("enum"), list) or "const" in s:
        expected = s["type"] if isinstance(s.get("type"), str) else "a literal value"
        push_validation_issue(
            ctx,
            component,
            path,
            {
                "code": "type-mismatch",
                "expected": expected,
                "actual": f'component "{element["typeName"]}"',
            },
        )
        return True
    return False


def _validate_object_value(
    value: Any,
    s: dict[str, Any],
    component: str,
    path: str,
    ctx: dict[str, Any],
) -> Any:
    if not isinstance(value, dict):
        push_validation_issue(
            ctx,
            component,
            path,
            {"code": "type-mismatch", "expected": "object", "actual": js_type(value)},
        )
        return INVALID
    out: dict[str, Any] | None = None
    props = s.get("properties") if isinstance(s.get("properties"), dict) else {}
    required = s.get("required") if isinstance(s.get("required"), list) else []
    invalid = False

    if not ctx.get("partial", False):
        for key in required:
            present = key in value
            if not present or value[key] is None:
                fallback = get_schema_default_value(props.get(key))
                if fallback is not UNSET:
                    if out is None:
                        out = dict(value)
                    out[key] = fallback
                    continue
                push_validation_issue(
                    ctx,
                    component,
                    f"{path}/{key}",
                    {"code": "null-required" if present else "missing-required"},
                )
                invalid = True

    for key, sub in props.items():
        if key not in value:
            continue
        nxt = validate_schema_value(value[key], sub, component, f"{path}/{key}", ctx)
        if nxt is INVALID:
            nxt = resolve_invalid_value(key in required, get_schema_default_value(sub))
            if nxt is INVALID:
                invalid = True
                continue
        if nxt is value[key]:
            continue
        if out is None:
            out = dict(value)
        if nxt is UNSET:
            out.pop(key, None)
        else:
            out[key] = nxt

    return INVALID if invalid else (out if out is not None else value)


def _validate_array_value(
    value: Any,
    s: dict[str, Any],
    component: str,
    path: str,
    ctx: dict[str, Any],
) -> Any:
    if not isinstance(value, list):
        push_validation_issue(
            ctx,
            component,
            path,
            {"code": "type-mismatch", "expected": "array", "actual": js_type(value)},
        )
        return INVALID
    items = s.get("items")
    if not isinstance(items, dict):
        return value
    out: list[Any] | None = None
    for i, elem in enumerate(value):
        nxt = validate_schema_value(elem, items, component, f"{path}/{i}", ctx)
        if nxt is not elem and out is None:
            out = list(value[:i])
        if out is not None and nxt is not INVALID:
            out.append(nxt)
    return out if out is not None else value


def _validate_leaf_value(
    value: Any,
    s: dict[str, Any],
    component: str,
    path: str,
    ctx: dict[str, Any],
) -> bool:
    leaf = get_scalar_type_info(s)
    if "expectedType" not in leaf and "enumValues" not in leaf:
        return False
    if "enumValues" in leaf and ctx.get("partial", False):
        return False
    mismatch = _check_type_mismatch(value, leaf)
    if mismatch:
        push_validation_issue(ctx, component, path, {"code": "type-mismatch", **mismatch})
        return True
    return False


def validate_schema_value(
    value: Any,
    schema: Any,
    component: str,
    path: str,
    ctx: dict[str, Any],
) -> Any:
    """Recursively validate a materialized value against a JSON Schema fragment."""
    if not isinstance(schema, dict):
        return value
    if value is None or value is UNSET:
        return value
    if is_ast_node(value):
        return value
    if is_element_node(value):
        return INVALID if _validate_element_position(value, schema, component, path, ctx) else value
    if _is_composite_schema(schema):
        if not _is_only_component_slot(schema, ctx):
            return value
        actual = (
            "array"
            if isinstance(value, list)
            else ("plain object" if isinstance(value, dict) else js_type(value))
        )
        expected = " | ".join(n for n in _slot_ref_names(schema) if n is not None)
        push_validation_issue(
            ctx,
            component,
            path,
            {"code": "type-mismatch", "expected": expected, "actual": actual},
        )
        return INVALID

    t = schema.get("type")
    if t == "object":
        return _validate_object_value(value, schema, component, path, ctx)
    if t == "array":
        return _validate_array_value(value, schema, component, path, ctx)
    # Handle `type: ["number", "string"]` union of basic types
    if isinstance(t, list):
        actual = js_type(value)
        allowed = {("number" if x == "integer" else x) for x in t if isinstance(x, str)}
        if allowed and actual not in allowed:
            push_validation_issue(
                ctx,
                component,
                path,
                {"code": "type-mismatch", "expected": " | ".join(str(x) for x in t), "actual": actual},
            )
            return INVALID
        return value
    return INVALID if _validate_leaf_value(value, schema, component, path, ctx) else value


# ─── Error enrichment (spec 8.3) ─────────────────────────────────────────────


def _build_signature_hint(component_name: str, schema_def: dict[str, Any] | None) -> str | None:
    if not isinstance(schema_def, dict) or not isinstance(schema_def.get("properties"), dict):
        return None
    req = set(schema_def.get("required") or [])
    params = ", ".join(f"{k}*" if k in req else k for k in schema_def["properties"].keys())
    return f"Signature: {component_name}({params}) — * marks required"


def enrich_errors(
    validation_errors: list[dict[str, Any]],
    schema: dict[str, Any],
    component_names: list[str],
) -> list[dict[str, Any]]:
    """Convert parser ValidationErrors into structured OpenUIError objects with hints."""
    defs = schema.get("$defs") or {}
    out: list[dict[str, Any]] = []
    for ve in validation_errors:
        err: dict[str, Any] = {
            "source": "parser",
            "code": ve["code"],
            "message": ve["message"],
            "component": ve.get("component"),
            "statementId": ve.get("statementId"),
        }
        if ve.get("path"):
            err["path"] = ve["path"]
        if ve.get("severity"):
            err["severity"] = ve["severity"]
        code = ve["code"]
        if code == "unknown-component" and component_names:
            err["hint"] = f"Available components: {', '.join(component_names)}"
        elif code in ("missing-required", "null-required"):
            hint = _build_signature_hint(ve.get("component", ""), defs.get(ve.get("component", "")))
            if hint:
                err["hint"] = hint
        elif code == "inline-reserved":
            err["hint"] = f"Declare as a top-level statement: myVar = {ve.get('component', '')}(...)"
        out.append(err)
    return out


# ─── Form & input validation rules (spec 5.4) ────────────────────────────────

_NUMERIC_RULES = frozenset({"min", "max", "minLength", "maxLength"})
_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_JS_PARSE_FLOAT_RE = re.compile(r"^\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?|[+-]?Infinity)")


def _js_parse_float(val: str) -> float | None:
    """Match ECMAScript `parseFloat`: parses leading float prefix (`'12abc' -> 12.0`)."""
    m = _JS_PARSE_FLOAT_RE.match(val)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def parse_rule(rule: str) -> dict[str, Any]:
    idx = rule.find(":")
    if idx == -1:
        return {"type": rule}
    rtype = rule[:idx]
    raw_arg = rule[idx + 1 :]
    if rtype in _NUMERIC_RULES:
        try:
            num = float(raw_arg)
            arg: Any = int(num) if num.is_integer() else num
            return {"type": rtype, "arg": arg}
        except ValueError:
            pass
    return {"type": rtype, "arg": raw_arg}


def parse_rules(rules: Any) -> list[dict[str, Any]]:
    if not isinstance(rules, list):
        return []
    return [parse_rule(r) for r in rules if isinstance(r, str)]


def parse_structured_rules(rules: Any) -> list[dict[str, Any]]:
    if not isinstance(rules, dict):
        return []
    out: list[dict[str, Any]] = []
    for key, val in rules.items():
        if val is False or val is None or val is UNSET:
            continue
        if val is True:
            out.append({"type": key})
        else:
            out.append({"type": key, "arg": val})
    return out


def _is_empty_field(value: Any) -> bool:
    if value is None or value is UNSET or value == "":
        return True
    if isinstance(value, list) and len(value) == 0:
        return True
    if isinstance(value, dict):
        if "value" in value:
            return _is_empty_field(value["value"])
        if len(value) == 0:
            return True
    return False


def _v_required(value: Any, _arg: Any = None) -> str | None:
    if _is_empty_field(value):
        return "This field is required"
    if isinstance(value, dict):
        vals = list(value.values())
        if vals and all(isinstance(v, bool) for v in vals) and not any(vals):
            return "At least one option is required"
    return None


def _v_email(value: Any, _arg: Any = None) -> str | None:
    if _is_empty_field(value):
        return None
    if not isinstance(value, str):
        return "Please enter a valid email"
    return None if _EMAIL_RE.match(value) else "Please enter a valid email"


def _v_url(value: Any, _arg: Any = None) -> str | None:
    if _is_empty_field(value):
        return None
    if not isinstance(value, str):
        return "Please enter a valid URL"
    try:
        parsed = urlparse(value)
        if parsed.scheme and parsed.netloc:
            return None
        return "Please enter a valid URL"
    except Exception:
        return "Please enter a valid URL"


def _v_numeric(value: Any, _arg: Any = None) -> str | None:
    if _is_empty_field(value):
        return None
    if not isinstance(value, bool) and isinstance(value, (int, float)) and not math.isnan(value):
        return None
    if isinstance(value, str) and value.strip() != "":
        pf = _js_parse_float(value)
        if pf is not None and not math.isnan(pf):
            return None
    return "Must be a number"


def _v_min(value: Any, arg: Any = None) -> str | None:
    if _is_empty_field(value):
        return None
    n = (
        float(value)
        if (not isinstance(value, bool) and isinstance(value, (int, float)))
        else _js_parse_float(str(value))
    )
    if n is None or math.isnan(n):
        return None
    bound = float(arg)
    return None if n >= bound else f"Must be at least {arg}"


def _v_max(value: Any, arg: Any = None) -> str | None:
    if _is_empty_field(value):
        return None
    n = (
        float(value)
        if (not isinstance(value, bool) and isinstance(value, (int, float)))
        else _js_parse_float(str(value))
    )
    if n is None or math.isnan(n):
        return None
    bound = float(arg)
    return None if n <= bound else f"Must be no more than {arg}"


def _v_min_length(value: Any, arg: Any = None) -> str | None:
    if _is_empty_field(value) or not isinstance(value, str):
        return None
    bound = int(arg)
    return None if len(value) >= bound else f"Must be at least {bound} characters"


def _v_max_length(value: Any, arg: Any = None) -> str | None:
    if _is_empty_field(value) or not isinstance(value, str):
        return None
    bound = int(arg)
    return None if len(value) <= bound else f"Must be no more than {bound} characters"


def _v_pattern(value: Any, arg: Any = None) -> str | None:
    if _is_empty_field(value) or not isinstance(value, str) or not isinstance(arg, str):
        return None
    try:
        return None if re.search(arg, value) else "Invalid format"
    except re.error:
        return None


BUILTIN_VALIDATORS: dict[str, Callable[[Any, Any], str | None]] = {
    "required": _v_required,
    "email": _v_email,
    "url": _v_url,
    "numeric": _v_numeric,
    "min": _v_min,
    "max": _v_max,
    "minLength": _v_min_length,
    "maxLength": _v_max_length,
    "pattern": _v_pattern,
}


def validate_field_value(
    value: Any,
    rules: list[dict[str, Any]],
    custom_validators: dict[str, Callable[[Any, Any], str | None]] | None = None,
) -> str | None:
    """Validate `value` against parsed rules. Returns first error string, or `None` if valid."""
    for rule in rules:
        rtype = rule.get("type", "")
        validator = (custom_validators or {}).get(rtype) or BUILTIN_VALIDATORS.get(rtype)
        if validator is None:
            continue
        err = validator(value, rule.get("arg"))
        if err:
            return err
    return None


def validate_library(library_spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Structural validator for a LibrarySpec dict (port of validate-library.ts)."""
    issues: list[dict[str, Any]] = []
    if not isinstance(library_spec, dict):
        return [{"code": "invalid-shape", "message": "chatLibrary must be an object."}]

    root = library_spec.get("root")
    schema = library_spec.get("schema")
    groups = library_spec.get("componentGroups")

    if root is not None and (not isinstance(root, str) or len(root) == 0):
        issues.append(
            {
                "code": "invalid-shape",
                "message": "chatLibrary.root, when present, must be a non-empty string.",
                "path": "root",
            }
        )

    if not isinstance(schema, dict):
        issues.append(
            {
                "code": "invalid-shape",
                "message": "chatLibrary.schema must be an object with a $defs map of component schemas.",
                "path": "schema",
            }
        )
        return issues

    defs = schema.get("$defs")
    if not isinstance(defs, dict) or len(defs) == 0:
        issues.append(
            {
                "code": "invalid-shape",
                "message": "chatLibrary.schema.$defs must be a non-empty object keyed by component name.",
                "path": "schema/$defs",
            }
        )
        return issues

    def_names = set(defs.keys())
    if isinstance(root, str) and root and root not in def_names:
        issues.append(
            {
                "code": "root-not-found",
                "message": f'Root component "{root}" was not found in schema.$defs.',
                "path": "root",
            }
        )

    def _collect_refs(node: Any, path: str) -> None:
        if isinstance(node, list):
            for idx, item in enumerate(node):
                _collect_refs(item, f"{path}/{idx}")
            return
        if not isinstance(node, dict):
            return
        ref = node.get("$ref")
        if isinstance(ref, str):
            m = _REF_PATTERN.match(ref)
            if not m or m.group(1) not in def_names:
                issues.append(
                    {
                        "code": "unresolved-ref",
                        "message": f'Unresolvable $ref "{ref}" at {path}.',
                        "path": path,
                    }
                )
        for k, v in node.items():
            if k != "$ref":
                _collect_refs(v, f"{path}/{k}")

    for name, d in defs.items():
        dpath = f"$defs/{name}"
        if not isinstance(d, dict):
            issues.append(
                {"code": "invalid-shape", "message": f"{dpath} must be an object.", "path": dpath}
            )
            continue
        props = d.get("properties")
        if props is not None and not isinstance(props, dict):
            issues.append(
                {
                    "code": "invalid-shape",
                    "message": f"{dpath}/properties must be an object.",
                    "path": f"{dpath}/properties",
                }
            )
        req = d.get("required")
        if req is not None:
            if not isinstance(req, list) or any(not isinstance(r, str) for r in req):
                issues.append(
                    {
                        "code": "invalid-required",
                        "message": f"{dpath}/required must be an array of property names.",
                        "path": f"{dpath}/required",
                    }
                )
            else:
                prop_keys = set(props.keys()) if isinstance(props, dict) else set()
                for r in req:
                    if r not in prop_keys:
                        issues.append(
                            {
                                "code": "invalid-required",
                                "message": f'{dpath} lists required property "{r}" not in properties.',
                                "path": f"{dpath}/required",
                            }
                        )
        _collect_refs(props, f"{dpath}/properties")

    for grp in groups or []:
        if (
            not isinstance(grp, dict)
            or not isinstance(grp.get("name"), str)
            or not isinstance(grp.get("components"), list)
        ):
            issues.append(
                {
                    "code": "invalid-shape",
                    "message": "Invalid componentGroups entry.",
                    "path": "componentGroups",
                }
            )
            continue
        for comp in grp["components"]:
            if not isinstance(comp, str) or comp not in def_names:
                issues.append(
                    {
                        "code": "unknown-group-component",
                        "message": f'Component group "{grp["name"]}" references unknown component "{comp}".',
                        "path": "componentGroups",
                    }
                )
    return issues
