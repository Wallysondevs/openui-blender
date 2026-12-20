"""Declarative Library builder, signature formatter, and callable adapter for OpenUI Lang 1.0."""

from __future__ import annotations

import copy
import inspect
import re
from typing import Any, Callable

from .builtins import ACTION_DEFS, is_builtin, is_reserved_call
from .prompt import generate_system_prompt
from .types import PropDef

_IDENT_RE = re.compile(r"^[A-Z][A-Za-z0-9_]*$")
_BINDING_SIG_RE = re.compile(r"(\w+)\??:\s*\$binding<")

_PRIMITIVE_SCHEMA_TYPES = frozenset({"string", "number", "integer", "boolean", "object", "array"})


def invoke_callable(
    fn: Callable[..., Any],
    args_dict: dict[str, Any],
    param_names: list[str] | None = None,
) -> Any:
    """Invoke a Python function or action handler flexibly.

    Supports both:
    - Pythonic positional/keyword parameters (`lambda text: text.upper()`, `def f(a, b=1): ...`)
    - JS-style single dict parameter (`lambda args: args['text'].upper()`)
    - Zero-arg handlers (`lambda: ...`)
    """
    declared = list(param_names) if param_names is not None else list(args_dict.keys())
    try:
        sig = inspect.signature(fn)
    except (ValueError, TypeError):
        return fn(*[args_dict.get(p) for p in declared])

    params = list(sig.parameters.values())
    pos_params = [
        p
        for p in params
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    kw_only_params = [p for p in params if p.kind == inspect.Parameter.KEYWORD_ONLY]
    has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
    has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params)

    # Zero-arg callable
    if not pos_params and not kw_only_params and not has_varargs and not has_varkw:
        return fn()

    # Single positional parameter check: distinguish dict-style `lambda args: ...` from 1-arg `lambda x: ...`
    if len(pos_params) == 1 and not kw_only_params and not has_varargs and not has_varkw:
        pname = pos_params[0].name
        if len(declared) != 1:
            return fn(args_dict)
        if pname in ("args", "params", "payload", "data") and declared[0] not in (
            "args",
            "params",
            "payload",
            "data",
        ):
            return fn(args_dict)
        return fn(args_dict.get(declared[0]))

    # Keyword dispatch when parameter names match or `**kwargs` is accepted
    accepted_kw_names = {
        p.name
        for p in params
        if p.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
    }
    if has_varkw or (args_dict and all(k in accepted_kw_names for k in args_dict.keys())):
        return fn(**args_dict)

    # Positional fallback in declared parameter order
    ordered_vals = [args_dict.get(p) for p in declared]
    if not has_varargs and len(ordered_vals) > len(pos_params):
        ordered_vals = ordered_vals[: len(pos_params)]
    return fn(*ordered_vals)


# ─── Schema & Signature Generation from PropDef ──────────────────────────────


def _type_token_to_schema_and_sig(
    type_token: str,
    component_names: set[str],
    action_names: set[str],
) -> tuple[dict[str, Any], str]:
    if type_token in ("ActionExpression", "action"):
        return {"$ref": "#/$defs/ActionExpression"}, "ActionExpression"
    if type_token == "any":
        return {}, "any"
    if type_token in ("string", "boolean", "object"):
        return {"type": type_token}, type_token
    if type_token in ("number", "integer"):
        return {"type": type_token}, "number"
    if type_token == "array":
        return {"type": "array"}, "any[]"
    if type_token.startswith("@"):
        act = type_token[1:]
        return {"$ref": f"#/$defs/{act}"}, f"@{act}"
    if type_token in action_names or type_token in ("OpenUrl", "ToAssistant"):
        return {"$ref": f"#/$defs/{type_token}"}, f"@{type_token}"
    if type_token in ("*", "Component") and type_token not in component_names:
        if component_names:
            return (
                {"anyOf": [{"$ref": f"#/$defs/{c}"} for c in component_names]},
                "any",
            )
        return {}, "any"
    if type_token in component_names:
        return {"$ref": f"#/$defs/{type_token}"}, type_token
    if type_token.endswith("[]"):
        inner_tok = type_token[:-2]
        inner_s, inner_sig = _type_token_to_schema_and_sig(inner_tok, component_names, action_names)
        schema: dict[str, Any] = {"type": "array"}
        if inner_s:
            schema["items"] = inner_s
        sig = f"({inner_sig})[]" if " | " in inner_sig else f"{inner_sig}[]"
        return schema, sig
    return {"type": type_token} if type_token in _PRIMITIVE_SCHEMA_TYPES else {"$ref": f"#/$defs/{type_token}"}, type_token


def _schema_to_sig_type(
    schema: dict[str, Any],
    component_names: set[str],
    action_names: set[str],
) -> str:
    if "$ref" in schema and isinstance(schema["$ref"], str):
        ref_target = schema["$ref"].rsplit("/", 1)[-1]
        if ref_target == "ActionExpression":
            return "ActionExpression"
        if ref_target in action_names or ref_target in ("OpenUrl", "ToAssistant"):
            return f"@{ref_target}"
        return ref_target

    if isinstance(schema.get("anyOf"), list) or isinstance(schema.get("oneOf"), list):
        opts = schema.get("anyOf") or schema.get("oneOf") or []
        parts = [
            _schema_to_sig_type(o, component_names, action_names)
            for o in opts
            if isinstance(o, dict)
        ]
        # Collapse full-library component union into `any` when every library component is listed
        if component_names and set(parts) == component_names and len(parts) > 3:
            return "any"
        return " | ".join(parts) if parts else "any"

    if isinstance(schema.get("enum"), list):
        return " | ".join(f'"{v}"' for v in schema["enum"])

    if "const" in schema:
        v = schema["const"]
        return f'"{v}"' if isinstance(v, str) else str(v)

    t = schema.get("type")
    if isinstance(t, list):
        mapped = [("number" if x == "integer" else str(x)) for x in t]
        return " | ".join(mapped)
    if t == "string":
        return "string"
    if t in ("number", "integer"):
        return "number"
    if t == "boolean":
        return "boolean"
    if t == "array":
        items = schema.get("items")
        if isinstance(items, dict):
            inner_sig = _schema_to_sig_type(items, component_names, action_names)
            if inner_sig == "any":
                return "any[]"
            is_union = " | " in inner_sig
            return f"({inner_sig})[]" if is_union else f"{inner_sig}[]"
        return "any[]"
    if t == "object":
        props = schema.get("properties")
        if isinstance(props, dict) and props:
            req = schema.get("required") or []
            fields = [
                f"{k}{'' if k in req else '?'}: {_schema_to_sig_type(v, component_names, action_names)}"
                for k, v in props.items()
                if isinstance(v, dict)
            ]
            return "{" + ", ".join(fields) + "}"
        return "{}"
    return "any"


def _compile_prop_def(
    prop: PropDef,
    component_names: set[str],
    action_names: set[str],
) -> tuple[dict[str, Any], str]:
    """Return `(json_schema_property_dict, signature_type_str)` for a `PropDef`."""
    if prop.schema is not None:
        s = copy.deepcopy(prop.schema)
        if prop.default is not None and "default" not in s:
            s["default"] = prop.default
        if prop.description and "description" not in s:
            s["description"] = prop.description
        base_sig = _schema_to_sig_type(s, component_names, action_names)
        sig_type = f"$binding<{base_sig}>" if prop.bindable else base_sig
        return s, sig_type

    if prop.enum is not None:
        s = {"type": "string", "enum": list(prop.enum)}
        base_sig = " | ".join(f'"{v}"' for v in prop.enum)
    elif isinstance(prop.type, list):
        sub_schemas: list[dict[str, Any]] = []
        sub_sigs: list[str] = []
        all_primitive = True
        prim_types: list[str] = []
        for tok in prop.type:
            sub_s, sub_sig = _type_token_to_schema_and_sig(tok, component_names, action_names)
            sub_schemas.append(sub_s)
            sub_sigs.append(sub_sig)
            if set(sub_s.keys()) == {"type"} and isinstance(sub_s["type"], str):
                prim_types.append(sub_s["type"])
            else:
                all_primitive = False
        if all_primitive and prim_types:
            s = {"type": prim_types}
        else:
            s = {"anyOf": sub_schemas}
        base_sig = " | ".join(sub_sigs)
    elif prop.type == "array" or prop.items_ref is not None:
        s = {"type": "array"}
        if prop.items_ref is None:
            base_sig = "any[]"
        elif isinstance(prop.items_ref, list):
            item_schemas = []
            item_sigs = []
            for r in prop.items_ref:
                rs, rsig = _type_token_to_schema_and_sig(r, component_names, action_names)
                item_schemas.append(rs)
                item_sigs.append(rsig)
            s["items"] = {"anyOf": item_schemas} if len(item_schemas) > 1 else item_schemas[0]
            joined = " | ".join(item_sigs)
            base_sig = f"({joined})[]" if len(item_sigs) > 1 else f"{joined}[]"
        elif prop.items_ref in ("*", "Component", "any") and prop.items_ref not in component_names:
            if prop.items_ref in ("*", "Component") and component_names:
                s["items"] = {"anyOf": [{"$ref": f"#/$defs/{c}"} for c in component_names]}
            base_sig = "any[]"
        else:
            rs, rsig = _type_token_to_schema_and_sig(prop.items_ref, component_names, action_names)
            if rs:
                s["items"] = rs
            base_sig = f"({rsig})[]" if " | " in rsig else f"{rsig}[]"
    else:
        s, base_sig = _type_token_to_schema_and_sig(prop.type, component_names, action_names)
        if prop.type == "object" and base_sig == "object":
            base_sig = "{}"

    if prop.default is not None:
        s["default"] = prop.default
    if prop.description:
        s["description"] = prop.description

    sig_type = f"$binding<{base_sig}>" if prop.bindable else base_sig
    return s, sig_type


def _collect_referenced_defs(node: Any, out: set[str]) -> None:
    if isinstance(node, list):
        for x in node:
            _collect_referenced_defs(x, out)
    elif isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/$defs/"):
            out.add(ref.split("#/$defs/", 1)[1])
        for v in node.values():
            _collect_referenced_defs(v, out)


# ─── Public Definition Helpers ───────────────────────────────────────────────


def _coerce_prop_def(p: PropDef | dict[str, Any]) -> PropDef:
    if isinstance(p, PropDef):
        return p
    if isinstance(p, dict):
        return PropDef(**p)
    raise TypeError(f"Expected PropDef or dict, got {type(p)!r}")


def define_component(
    name: str,
    props: list[PropDef] | None = None,
    description: str = "",
) -> dict[str, Any]:
    """Define a UI component for `create_library`."""
    if not _IDENT_RE.match(name):
        raise ValueError(f'Component name "{name}" must start with an uppercase letter and be a valid identifier.')
    if is_builtin(name) or is_reserved_call(name):
        raise ValueError(f'Component name "{name}" collides with a reserved or built-in name.')
    coerced = [_coerce_prop_def(p) for p in (props or [])]
    return {
        "name": name,
        "props": coerced,
        "description": description,
    }


def define_function(
    name: str,
    params: list[PropDef] | None = None,
    fn: Callable[..., Any] | None = None,
    returns: str = "any",
    description: str = "",
) -> dict[str, Any]:
    """Define a pure custom `@Function` for `create_library`."""
    if not _IDENT_RE.match(name):
        raise ValueError(f'Function name "{name}" must start with an uppercase letter.')
    if is_builtin(name) or is_reserved_call(name):
        raise ValueError(f'Function name "{name}" collides with a reserved or built-in name.')
    coerced = [_coerce_prop_def(p) for p in (params or [])]
    return {
        "name": name,
        "params": coerced,
        "fn": fn,
        "returns": returns,
        "description": description,
    }


def define_action(
    name: str,
    params: list[PropDef] | None = None,
    description: str = "",
) -> dict[str, Any]:
    """Define a custom `@Action` step for `create_library`."""
    if not _IDENT_RE.match(name):
        raise ValueError(f'Action name "{name}" must start with an uppercase letter.')
    if is_builtin(name) or is_reserved_call(name):
        raise ValueError(f'Action name "{name}" collides with a reserved or built-in name.')
    coerced = [_coerce_prop_def(p) for p in (params or [])]
    return {
        "name": name,
        "params": coerced,
        "description": description,
    }


# ─── Library Class ───────────────────────────────────────────────────────────


class Library:
    """OpenUI 1.0 component, function, and action library."""

    def __init__(
        self,
        *,
        components: dict[str, dict[str, Any]],
        root: str | None = "Stack",
        functions: dict[str, dict[str, Any]] | None = None,
        actions: dict[str, dict[str, Any]] | None = None,
        component_groups: list[dict[str, Any]] | None = None,
        library_id: str | None = None,
        version: str | None = "1.0.0",
        raw_spec: dict[str, Any] | None = None,
    ) -> None:
        self.components = components
        self.root = root
        self.functions = functions or {}
        self.actions = actions or {}
        self.component_groups = component_groups
        self.id = library_id
        self.version = version
        self._raw_spec = copy.deepcopy(raw_spec) if raw_spec is not None else None
        self._bindable_map: dict[str, set[str]] = {}
        self._build_bindable_map()

    def _build_bindable_map(self) -> None:
        self._bindable_map.clear()
        for cname, cdef in self.components.items():
            bset: set[str] = set()
            for p in cdef.get("props") or []:
                if isinstance(p, PropDef) and p.bindable:
                    bset.add(p.name)
                elif isinstance(p, dict) and p.get("bindable"):
                    bset.add(p["name"])
            if "bindable_props" in cdef:
                bset.update(cdef["bindable_props"])
            self._bindable_map[cname] = bset

    def is_prop_bindable(self, component_name: str, prop_name: str) -> bool:
        """Return True if `component_name.prop_name` is a reactive `$binding<T>` prop."""
        return prop_name in self._bindable_map.get(component_name, set())

    def _compile_all(self) -> tuple[dict[str, Any], dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        comp_names = list(self.components.keys())
        comp_name_set = set(comp_names)
        act_name_set = set(self.actions.keys())

        properties_top: dict[str, Any] = {
            cname: {"$ref": f"#/$defs/{cname}"} for cname in comp_names
        }
        defs: dict[str, Any] = {}
        comp_specs: dict[str, dict[str, Any]] = {}

        for cname, cdef in self.components.items():
            cprops: dict[str, Any] = {}
            creq: list[str] = []
            sig_parts: list[str] = []
            for p in cdef.get("props") or []:
                prop = _coerce_prop_def(p)
                pschema, psig = _compile_prop_def(prop, comp_name_set, act_name_set)
                cprops[prop.name] = pschema
                is_opt = (not prop.required) or (prop.default is not None)
                if prop.required:
                    creq.append(prop.name)
                sig_parts.append(f"{prop.name}?: {psig}" if is_opt else f"{prop.name}: {psig}")

            cschema: dict[str, Any] = {
                "type": "object",
                "properties": cprops,
            }
            if cdef.get("description"):
                cschema["description"] = cdef["description"]
            if creq:
                cschema["required"] = creq
            defs[cname] = cschema
            comp_specs[cname] = {
                "signature": f"{cname}({', '.join(sig_parts)})",
                "description": cdef.get("description", ""),
            }

        fn_schemas: dict[str, Any] = {}
        fn_specs: dict[str, dict[str, Any]] = {}
        for fname, fdef in self.functions.items():
            fprops: dict[str, Any] = {}
            freq: list[str] = []
            sig_parts = []
            for p in fdef.get("params") or []:
                prop = _coerce_prop_def(p)
                pschema, psig = _compile_prop_def(prop, comp_name_set, act_name_set)
                fprops[prop.name] = pschema
                is_opt = (not prop.required) or (prop.default is not None)
                if prop.required:
                    freq.append(prop.name)
                sig_parts.append(f"{prop.name}?: {psig}" if is_opt else f"{prop.name}: {psig}")
            fparams_schema: dict[str, Any] = {"type": "object", "properties": fprops}
            if freq:
                fparams_schema["required"] = freq
            ret_tok = fdef.get("returns", "any")
            ret_schema, ret_sig = (
                (copy.deepcopy(ret_tok), _schema_to_sig_type(ret_tok, comp_name_set, act_name_set))
                if isinstance(ret_tok, dict)
                else _type_token_to_schema_and_sig(str(ret_tok), comp_name_set, act_name_set)
            )
            entry_s: dict[str, Any] = {
                "description": fdef.get("description", ""),
                "params": fparams_schema,
            }
            if ret_schema:
                entry_s["returns"] = ret_schema
            fn_schemas[fname] = entry_s
            sig_full = f"{fname}({', '.join(sig_parts)})"
            if ret_sig:
                sig_full += f" → {ret_sig}"
            fn_specs[fname] = {
                "signature": sig_full,
                "description": fdef.get("description", ""),
            }

        act_schemas: dict[str, Any] = {}
        act_specs: dict[str, dict[str, Any]] = {}
        custom_act_defs: dict[str, Any] = {}
        for aname, adef in self.actions.items():
            aprops: dict[str, Any] = {}
            areq: list[str] = []
            sig_parts = []
            for p in adef.get("params") or []:
                prop = _coerce_prop_def(p)
                pschema, psig = _compile_prop_def(prop, comp_name_set, act_name_set)
                aprops[prop.name] = pschema
                is_opt = (not prop.required) or (prop.default is not None)
                if prop.required:
                    areq.append(prop.name)
                sig_parts.append(f"{prop.name}?: {psig}" if is_opt else f"{prop.name}: {psig}")
            aparams_schema: dict[str, Any] = {"type": "object", "properties": aprops}
            if areq:
                aparams_schema["required"] = areq
            act_schemas[aname] = {
                "description": adef.get("description", ""),
                "params": aparams_schema,
            }
            act_specs[aname] = {
                "signature": f"{aname}({', '.join(sig_parts)})",
                "description": adef.get("description", ""),
            }
            custom_act_defs[aname] = {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "const": aname},
                    "params": copy.deepcopy(aparams_schema),
                },
                "required": ["type", "params"],
            }

        # Add referenced built-in/custom action $defs (ActionExpression, OpenUrl, CopyToClipboard, etc.)
        referenced_defs: set[str] = set()
        _collect_referenced_defs(defs, referenced_defs)
        for ref_name in referenced_defs:
            if ref_name in defs:
                continue
            if ref_name in ACTION_DEFS:
                defs[ref_name] = copy.deepcopy(ACTION_DEFS[ref_name])
            elif ref_name in custom_act_defs:
                defs[ref_name] = custom_act_defs[ref_name]

        full_schema: dict[str, Any] = {
            "properties": properties_top,
            "$defs": defs,
        }
        if fn_schemas:
            full_schema["functions"] = fn_schemas
        if act_schemas:
            full_schema["actions"] = act_schemas

        return full_schema, comp_specs, fn_specs, act_specs

    def to_json_schema(self) -> dict[str, Any]:
        """Return the valid `LibraryJSONSchema` dict."""
        if self._raw_spec is not None and isinstance(self._raw_spec.get("schema"), dict):
            return copy.deepcopy(self._raw_spec["schema"])
        schema, _, _, _ = self._compile_all()
        return schema

    # Alias for JS-style callers
    toJSONSchema = to_json_schema

    def to_spec(self) -> dict[str, Any]:
        """Return the valid `LibrarySpec` JSON document (spec prompt.md section 2)."""
        if self._raw_spec is not None:
            return copy.deepcopy(self._raw_spec)
        schema, comp_specs, fn_specs, act_specs = self._compile_all()
        spec: dict[str, Any] = {}
        if self.id is not None:
            spec["id"] = self.id
        if self.version is not None:
            spec["version"] = self.version
        if self.root is not None:
            spec["root"] = self.root
        spec["schema"] = schema
        spec["components"] = comp_specs
        if self.component_groups:
            spec["componentGroups"] = copy.deepcopy(self.component_groups)
        if fn_specs:
            spec["functions"] = fn_specs
        if act_specs:
            spec["actions"] = act_specs
        return spec

    toSpec = to_spec

    def prompt(
        self,
        preamble: str = "",
        rules: list[str] | None = None,
        examples: list[str] | None = None,
        edit_mode: bool = True,
        bindings: bool = True,
        tools: list[dict[str, Any] | str] | None = None,
        **extra_options: Any,
    ) -> str:
        """Generate the deterministic OpenUI Lang 1.0 system prompt for this library."""
        opts: dict[str, Any] = {
            "edit_mode": edit_mode,
            "bindings": bindings,
            **extra_options,
        }
        if preamble:
            opts["preamble"] = preamble
        if rules is not None:
            opts["rules"] = rules
        if examples is not None:
            opts["examples"] = examples
        if tools is not None:
            opts["tools"] = tools
        return generate_system_prompt(self.to_spec(), **opts)

    def get_runtime_functions(self) -> dict[str, dict[str, Any]]:
        """Build the evaluator's `functions` map (`params`, `returns`, callable `fn`)."""
        schema = self.to_json_schema()
        schema_fns = schema.get("functions") or {}
        out: dict[str, dict[str, Any]] = {}
        for fname, fschema in schema_fns.items():
            fdef = self.functions.get(fname)
            raw_fn = fdef.get("fn") if fdef else None
            if raw_fn is None:
                continue
            param_names = list(((fschema.get("params") or {}).get("properties") or {}).keys())

            def _wrapped(
                args_obj: dict[str, Any],
                _fn: Callable[..., Any] = raw_fn,
                _pnames: list[str] = param_names,
            ) -> Any:
                return invoke_callable(_fn, args_obj, _pnames)

            out[fname] = {**fschema, "fn": _wrapped}
        return out

    def get_action_param_names(self, action_name: str) -> list[str]:
        schema = self.to_json_schema()
        act_schema = (schema.get("actions") or {}).get(action_name)
        if isinstance(act_schema, dict) and isinstance(act_schema.get("params"), dict):
            props = act_schema["params"].get("properties")
            if isinstance(props, dict):
                return list(props.keys())
        adef = self.actions.get(action_name)
        if adef:
            return [(_coerce_prop_def(p)).name for p in adef.get("params") or []]
        return []

    @classmethod
    def from_spec(
        cls,
        spec_dict: dict[str, Any],
        custom_functions: dict[str, Callable[..., Any]] | None = None,
    ) -> Library:
        """Construct a `Library` directly from a `LibrarySpec` JSON dict (e.g. `library.json`)."""
        schema = spec_dict.get("schema") or {}
        defs = schema.get("$defs") or {}
        comp_entries = spec_dict.get("components") or {}

        components: dict[str, dict[str, Any]] = {}
        comp_names = list(comp_entries.keys()) if comp_entries else list((schema.get("properties") or {}).keys())
        for cname in comp_names:
            cinfo = comp_entries.get(cname) or {}
            sig = cinfo.get("signature") or ""
            bindable = {m.group(1) for m in _BINDING_SIG_RE.finditer(sig)}
            cdef_schema = defs.get(cname) or {}
            props_dict = cdef_schema.get("properties") or {}
            req_set = set(cdef_schema.get("required") or [])
            prop_defs = [
                PropDef(
                    name=pname,
                    required=pname in req_set,
                    default=pschema.get("default") if isinstance(pschema, dict) else None,
                    bindable=pname in bindable,
                    description=(pschema.get("description") or "") if isinstance(pschema, dict) else "",
                    schema=copy.deepcopy(pschema) if isinstance(pschema, dict) else None,
                )
                for pname, pschema in props_dict.items()
            ]
            components[cname] = {
                "name": cname,
                "props": prop_defs,
                "description": cinfo.get("description") or cdef_schema.get("description") or "",
                "bindable_props": bindable,
            }

        functions: dict[str, dict[str, Any]] = {}
        schema_fns = schema.get("functions") or {}
        for fname, fschema in schema_fns.items():
            fprops = (fschema.get("params") or {}).get("properties") or {}
            freq = set((fschema.get("params") or {}).get("required") or [])
            pdefs = [
                PropDef(
                    name=pname,
                    required=pname in freq,
                    default=ps.get("default") if isinstance(ps, dict) else None,
                    schema=copy.deepcopy(ps) if isinstance(ps, dict) else None,
                )
                for pname, ps in fprops.items()
            ]
            functions[fname] = {
                "name": fname,
                "params": pdefs,
                "fn": (custom_functions or {}).get(fname),
                "returns": fschema.get("returns") or "any",
                "description": fschema.get("description") or "",
            }

        actions: dict[str, dict[str, Any]] = {}
        schema_acts = schema.get("actions") or {}
        for aname, aschema in schema_acts.items():
            aprops = (aschema.get("params") or {}).get("properties") or {}
            areq = set((aschema.get("params") or {}).get("required") or [])
            pdefs = [
                PropDef(
                    name=pname,
                    required=pname in areq,
                    default=ps.get("default") if isinstance(ps, dict) else None,
                    schema=copy.deepcopy(ps) if isinstance(ps, dict) else None,
                )
                for pname, ps in aprops.items()
            ]
            actions[aname] = {
                "name": aname,
                "params": pdefs,
                "description": aschema.get("description") or "",
            }

        return cls(
            components=components,
            root=spec_dict.get("root"),
            functions=functions,
            actions=actions,
            component_groups=spec_dict.get("componentGroups"),
            library_id=spec_dict.get("id"),
            version=spec_dict.get("version"),
            raw_spec=spec_dict,
        )


def _normalize_named_items(items: list[dict[str, Any]] | dict[str, dict[str, Any]] | None) -> list[dict[str, Any]]:
    if items is None:
        return []
    if isinstance(items, dict):
        return list(items.values())
    return list(items)


def create_library(
    components: list[dict[str, Any]] | dict[str, dict[str, Any]],
    root: str | None = "Stack",
    functions: list[dict[str, Any]] | dict[str, dict[str, Any]] | None = None,
    actions: list[dict[str, Any]] | dict[str, dict[str, Any]] | None = None,
    library_id: str | None = None,
    version: str | None = "1.0.0",
    component_groups: list[dict[str, Any]] | None = None,
) -> Library:
    """Create a validated OpenUI 1.0 `Library` from component, function, and action definitions."""
    comp_map: dict[str, dict[str, Any]] = {}
    claimed_names: set[str] = set()

    for c in _normalize_named_items(components):
        cname = c["name"]
        if is_builtin(cname) or is_reserved_call(cname) or cname in claimed_names:
            raise ValueError(
                f'[create_library] Component "{cname}" collides with a built-in or existing name.'
            )
        claimed_names.add(cname)
        comp_map[cname] = c

    if root is not None and root not in comp_map:
        avail = ", ".join(comp_map.keys())
        raise ValueError(
            f'[create_library] Root component "{root}" was not found in components. Available: {avail}'
        )

    fn_map: dict[str, dict[str, Any]] = {}
    for f in _normalize_named_items(functions):
        fname = f["name"]
        if is_builtin(fname) or is_reserved_call(fname) or fname in claimed_names:
            raise ValueError(
                f'[create_library] Function "{fname}" collides with a built-in, component, or existing name.'
            )
        claimed_names.add(fname)
        fn_map[fname] = f

    act_map: dict[str, dict[str, Any]] = {}
    for a in _normalize_named_items(actions):
        aname = a["name"]
        if is_builtin(aname) or is_reserved_call(aname) or aname in claimed_names:
            raise ValueError(
                f'[create_library] Action "{aname}" collides with a built-in, component, function, or existing name.'
            )
        claimed_names.add(aname)
        act_map[aname] = a

    return Library(
        components=comp_map,
        root=root,
        functions=fn_map,
        actions=act_map,
        component_groups=component_groups,
        library_id=library_id,
        version=version,
    )
