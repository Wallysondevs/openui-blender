"""Batch & streaming parser, fence/comment stripper, and schema compiler for OpenUI Lang 1.0."""

from __future__ import annotations

import re
from typing import Any

from .builtins import ACTION_DEFS, BUILTIN_CALLS, RESERVED_CALLS, is_builtin, is_reserved_call
from .evaluator import evaluate
from .expressions import parse_expression
from .lexer import tokenize
from .materialize import materialize_expr, materialize_value, with_statement, with_statement_id
from .statements import RawStmt, auto_close, split
from .tokens import T
from .types import UNSET, is_ast_node, is_element_node, walk_ast
from .validation import get_schema_default_value, push_validation_issue

DEFAULT_ROOT_STATEMENT_ID = "root"

_STATEMENT_START = re.compile(r"^\s*\$?[A-Za-z_]\w*\s*=(?!=)")
_FENCE_LINE = re.compile(r"^[ \t]*```[ \t]*([\w.+-]*)[ \t]*(.*?)[ \t]*\r?$")
_LEADING_COMMENTS = re.compile(r"^(\s*(//|#)[^\n]*\n)+")
_TAIL_STATE_RE = re.compile(r"\$\w+$")
_RECURSIVE_SCHEMA_RE = re.compile(r"^__schema\d+$")


# ─── Fence & comment stripping (spec 1.2) ────────────────────────────────────


def _opener_code(tag: str, rest: str) -> str | None:
    if _STATEMENT_START.match(rest):
        return rest
    if tag and rest.startswith("=") and not rest.startswith("=="):
        return f"{tag} {rest}"
    return None


def _scan_code(line: str, state: dict[str, Any]) -> None:
    i = 0
    n = len(line)
    while i < n:
        c = line[i]
        if state["open"]:
            if c == "\\":
                i += 1
            elif c == '"':
                state["open"] = False
        elif c == '"':
            state["open"] = True
        elif c in ("(", "[", "{"):
            state["depth"] += 1
        elif c in (")", "]", "}") and state["depth"] > 0:
            state["depth"] -= 1
        i += 1


def _starts_program(block: str) -> bool:
    stripped = _LEADING_COMMENTS.sub("", block)
    return bool(_STATEMENT_START.match(stripped))


def strip_fences(text: str) -> str:
    """Extract the OpenUI Lang program from markdown code fences (spec 1.2)."""
    if "```" not in text:
        return text
    blocks: list[str] = []
    outside: list[str] = []
    body: list[str] | None = None
    script = False
    scan = {"open": False, "depth": 0}

    for line in text.split("\n"):
        fence = None if scan["open"] else _FENCE_LINE.match(line)
        if not fence:
            if script:
                continue
            (body if body is not None else outside).append(line)
            if (
                scan["open"]
                or scan["depth"] > 0
                or body is not None
                or _STATEMENT_START.match(line)
            ):
                _scan_code(line, scan)
            continue

        scan["depth"] = 0
        tag = fence.group(1) or ""
        rest = fence.group(2) or ""
        if body is not None:
            if not script:
                blocks.append("\n".join(body))
            body = None
            script = False
            continue
        if "```" in rest:
            continue
        code = _opener_code(tag, rest)
        script = tag.lower() == "openui-js"
        body = [] if code is None else [code]

    if body is not None and not script:
        blocks.append("\n".join(body))
    if any(_starts_program(b) for b in blocks):
        return "\n".join(blocks)
    unfenced = any(_STATEMENT_START.match(l) for l in outside)
    if unfenced or all(b.strip() == "" for b in blocks):
        return "\n".join(outside)
    return "\n".join(blocks)


def strip_comments(text: str) -> str:
    """Strip `//` and `#` line comments outside of strings."""
    in_str: str | None = None
    out_lines: list[str] = []
    for line in text.split("\n"):
        i = 0
        n = len(line)
        cut_line = line
        while i < n:
            c = line[i]
            if in_str is not None:
                if c == "\\" and i + 1 < n:
                    i += 2
                    continue
                if c == in_str:
                    in_str = None
                i += 1
                continue
            if c in ('"', "'"):
                in_str = c
                i += 1
                continue
            if c == "#" or (c == "/" and i + 1 < n and line[i + 1] == "/"):
                cut_line = line[:i].rstrip()
                break
            i += 1
        out_lines.append(cut_line)
    return "\n".join(out_lines)


def preprocess(text: str) -> str:
    return strip_comments(strip_fences(text.strip())).strip()


# ─── Statement classification & result building ──────────────────────────────


def _empty_result(incomplete: bool = True) -> dict[str, Any]:
    return {
        "root": None,
        "meta": {
            "incomplete": incomplete,
            "unresolved": [],
            "orphaned": [],
            "statementCount": 0,
            "errors": [],
        },
        "stateDeclarations": {},
        "queryStatements": [],
        "mutationStatements": [],
    }


def collect_query_deps(node: Any) -> list[str]:
    if not is_ast_node(node):
        return []
    refs: list[str] = []
    seen: set[str] = set()

    def _visit(cur: dict[str, Any]) -> None:
        if cur.get("k") == "StateRef":
            name = cur["n"]
            if name not in seen:
                seen.add(name)
                refs.append(name)

    walk_ast(node, _visit)
    return refs


def _collect_query_reads(nodes: list[dict[str, Any] | None]) -> list[str]:
    reads: list[str] = []
    seen: set[str] = set()
    for node in nodes:
        if not node or not is_ast_node(node):
            continue

        def _visit(cur: dict[str, Any]) -> None:
            if cur.get("k") == "RuntimeRef" and cur.get("refType") == "query":
                name = cur["n"]
                if name not in seen:
                    seen.add(name)
                    reads.append(name)

        walk_ast(node, _visit)
    return reads


def _find_query_cycles(queries: list[dict[str, Any]]) -> list[list[str]]:
    order = {q["statementId"]: idx for idx, q in enumerate(queries)}
    reads = {q["statementId"]: q.get("waitFor") or [] for q in queries}
    done: set[str] = set()
    path: list[str] = []
    cycles: list[list[str]] = []

    def _visit(qid: str) -> None:
        path.append(qid)
        for dep in reads.get(qid, ()):
            if dep in path:
                at = path.index(dep)
                cycles.append(sorted(path[at:], key=lambda x: order.get(x, 0)))
            elif dep in reads and dep not in done:
                _visit(dep)
        path.pop()
        done.add(qid)

    for q in queries:
        qid = q["statementId"]
        if qid not in done:
            _visit(qid)
    return cycles


def _only_builtin_functions(node: dict[str, Any]) -> bool:
    ok = True

    def _visit(cur: dict[str, Any]) -> None:
        nonlocal ok
        if cur.get("k") == "Comp":
            c = BUILTIN_CALLS.get(cur["name"])
            if not c or c.get("kind") != "function":
                ok = False

    walk_ast(node, _visit)
    return ok


def _state_default(value: Any, declared: dict[str, Any]) -> Any:
    if is_ast_node(value):
        if _only_builtin_functions(value):
            return evaluate(
                value,
                {
                    "getState": lambda name: declared.get(name, None),
                    "resolveRef": lambda _name: None,
                },
            )
        return None
    if isinstance(value, list):
        return [_state_default(item, declared) for item in value]
    if isinstance(value, dict) and not is_element_node(value):
        return {k: _state_default(v, declared) for k, v in value.items()}
    return value


def _classify_statement(raw: RawStmt, expr: dict[str, Any]) -> dict[str, Any]:
    if expr.get("k") == "Comp" and expr["name"] == RESERVED_CALLS["Query"]:
        return {
            "kind": "query",
            "id": raw.id,
            "call": {"callee": "Query", "args": expr["args"]},
            "expr": expr,
        }
    if expr.get("k") == "Comp" and expr["name"] == RESERVED_CALLS["Mutation"]:
        return {
            "kind": "mutation",
            "id": raw.id,
            "call": {"callee": "Mutation", "args": expr["args"]},
            "expr": expr,
        }
    if raw.id_token_type == T.StateVar:
        return {"kind": "state", "id": raw.id, "init": expr}
    return {"kind": "value", "id": raw.id, "expr": expr}


def _extract_statements(
    stmts: list[dict[str, Any]],
    ctx: dict[str, Any],
    partial_ref: tuple[str, set[int]] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    state_declarations: dict[str, Any] = {}
    query_statements: list[dict[str, Any]] = []
    mutation_statements: list[dict[str, Any]] = []

    for stmt in stmts:
        kind = stmt["kind"]
        if kind == "state":
            state_declarations[stmt["id"]] = _state_default(
                materialize_value(stmt["init"], ctx), state_declarations
            )
        elif kind == "query":
            raw_args = stmt["call"]["args"]
            args = with_statement(
                ctx, stmt["id"], lambda ra=raw_args: [materialize_expr(a, ctx) for a in ra]
            )
            deps = collect_query_deps(args[1] if len(args) > 1 else None)
            wait_for = _collect_query_reads(
                [args[0] if len(args) > 0 else None, args[1] if len(args) > 1 else None]
            )
            qinfo: dict[str, Any] = {
                "statementId": stmt["id"],
                "toolAST": args[0] if len(args) > 0 else None,
                "argsAST": args[1] if len(args) > 1 else None,
                "defaultsAST": args[2] if len(args) > 2 else None,
                "refreshAST": args[3] if len(args) > 3 else None,
                "complete": True,
            }
            if deps:
                qinfo["deps"] = deps
            if wait_for:
                qinfo["waitFor"] = wait_for
            query_statements.append(qinfo)
        elif kind == "mutation":
            raw_args = stmt["call"]["args"]
            args = with_statement(
                ctx, stmt["id"], lambda ra=raw_args: [materialize_expr(a, ctx) for a in ra]
            )
            mutation_statements.append(
                {
                    "statementId": stmt["id"],
                    "toolAST": args[0] if len(args) > 0 else None,
                    "argsAST": args[1] if len(args) > 1 else None,
                }
            )

    for cycle in _find_query_cycles(query_statements):
        with_statement(
            ctx,
            cycle[0],
            lambda c=cycle: push_validation_issue(
                ctx, "Query", "", {"code": "query-cycle", "cycle": c}
            ),
        )

    for stmt in stmts:
        kind = stmt["kind"]
        nodes = (
            [stmt["init"]]
            if kind == "state"
            else ([stmt["expr"]] if kind == "value" else stmt["call"]["args"])
        )
        for node in nodes:
            for dep in collect_query_deps(node):
                if partial_ref is not None and dep == partial_ref[0] and id(stmt) in partial_ref[1]:
                    continue
                if dep not in state_declarations:
                    state_declarations[dep] = None

    return state_declarations, query_statements, mutation_statements


def _is_component_call(node: dict[str, Any] | None) -> bool:
    return (
        isinstance(node, dict)
        and node.get("k") == "Comp"
        and not node.get("fn")
        and not is_builtin(node["name"])
        and not is_reserved_call(node["name"])
    )


def _pick_entry(stmt_map: dict[str, dict[str, Any]], root_name: str | None) -> tuple[str, bool] | None:
    if DEFAULT_ROOT_STATEMENT_ID in stmt_map:
        return DEFAULT_ROOT_STATEMENT_ID, False
    if root_name:
        for stmt in stmt_map.values():
            if stmt["kind"] == "value" and _is_component_call(stmt["expr"]) and stmt["expr"]["name"] == root_name:
                return stmt["id"], True
    return None


def _resolves_to_component_call(node: dict[str, Any] | None, syms: dict[str, dict[str, Any]]) -> bool:
    seen: set[str] = set()
    cur = node
    while isinstance(cur, dict) and cur.get("k") == "Ref" and cur["n"] not in seen:
        seen.add(cur["n"])
        cur = syms.get(cur["n"])
    return _is_component_call(cur)


def _contains_component(node: dict[str, Any]) -> bool:
    found = False

    def _visit(cur: dict[str, Any]) -> None:
        nonlocal found
        if _is_component_call(cur):
            found = True

    walk_ast(node, _visit)
    return found


def _build_result(
    stmt_map: dict[str, dict[str, Any]],
    typed_stmts: list[dict[str, Any]],
    was_incomplete: bool,
    stmt_count: int,
    cat: dict[str, Any] | None,
    root_name: str | None = None,
    partial_ref: tuple[str, set[int]] | None = None,
) -> dict[str, Any]:
    entry = _pick_entry(stmt_map, root_name)
    entry_id = entry[0] if entry else None
    entry_fallback = entry[1] if entry else False

    syms: dict[str, dict[str, Any]] = {}
    for sid, stmt in stmt_map.items():
        expr = stmt["init"] if stmt["kind"] == "state" else stmt["expr"]
        syms[sid] = expr
        if not expr.get("_stamped"):
            expr["_stamped"] = True
            counter = 0

            def _stamp(node: dict[str, Any], s_id: str = sid, root_expr: dict[str, Any] = expr) -> None:
                nonlocal counter
                if _is_component_call(node):
                    if node is root_expr:
                        node["componentId"] = s_id
                    else:
                        node["componentId"] = f"{s_id}.{counter}"
                        counter += 1

            walk_ast(expr, _stamp)

    unres: list[str] = []
    errors: list[dict[str, Any]] = []
    unreached: set[str] = set()
    for sid, stmt in stmt_map.items():
        if sid == entry_id:
            continue
        if stmt["kind"] in ("state", "query", "mutation"):
            continue
        unreached.add(sid)

    ctx: dict[str, Any] = {
        "syms": syms,
        "cat": cat,
        "errors": errors,
        "unres": unres,
        "visited": set(),
        "partial": was_incomplete,
        "currentStatementId": entry_id,
        "unreached": unreached,
    }

    root: dict[str, Any] | None = None
    root_expression: dict[str, Any] | None = None
    if entry_id is not None:
        materialized = materialize_value(syms[entry_id], ctx)
        if is_element_node(materialized):
            root = with_statement_id(materialized, entry_id)
        elif is_ast_node(materialized) and _contains_component(materialized):
            root_expression = materialized

    state_decls, query_stmts, mutation_stmts = _extract_statements(typed_stmts, ctx, partial_ref)

    ctx["currentStatementId"] = entry_id
    comp_name = root_name or ""
    if entry is None:
        push_validation_issue(ctx, comp_name, "", {"code": "no-root", "reason": "missing"})
    elif root is None and root_expression is None and not _resolves_to_component_call(syms.get(entry_id), syms):
        push_validation_issue(ctx, comp_name, "", {"code": "no-root", "reason": "not-component"})
    elif entry_fallback:
        push_validation_issue(
            ctx, comp_name, "", {"code": "no-root", "reason": "fallback" if root is not None else "missing"}
        )

    orphaned = list(unreached) if entry is not None else []

    res: dict[str, Any] = {
        "root": root,
        "meta": {
            "incomplete": was_incomplete,
            "unresolved": unres,
            "orphaned": orphaned,
            "statementCount": stmt_count,
            "errors": errors,
        },
        "stateDeclarations": state_decls,
        "queryStatements": query_stmts,
        "mutationStatements": mutation_stmts,
    }
    if root_expression is not None:
        res["rootExpression"] = root_expression
    return res


# ─── Schema compiler ─────────────────────────────────────────────────────────


def _inline_data_refs(node: Any, defs: dict[str, Any], inlining: set[str] | None = None) -> Any:
    if not isinstance(node, (dict, list)):
        return node
    if isinstance(node, dict) and isinstance(node.get("$ref"), str):
        ref = node["$ref"]
        if ref not in defs or (inlining and ref in inlining):
            return node
        next_inlining = set(inlining or ())
        next_inlining.add(ref)
        body = _inline_data_refs(defs[ref], defs, next_inlining)
        beside = {k: v for k, v in node.items() if k != "$ref"}
        if isinstance(body, dict):
            return {**body, **beside}
        return node

    if isinstance(node, list):
        changed = False
        out_list: list[Any] = []
        for item in node:
            ni = _inline_data_refs(item, defs, inlining)
            if ni is not item:
                changed = True
            out_list.append(ni)
        return out_list if changed else node

    changed = False
    out_dict: dict[str, Any] = {}
    for k, v in node.items():
        nv = _inline_data_refs(v, defs, inlining)
        if nv is not v:
            changed = True
        out_dict[k] = nv
    return out_dict if changed else node


def _compile_params(schema_def: dict[str, Any], defs: dict[str, Any]) -> list[dict[str, Any]]:
    properties = schema_def.get("properties") if isinstance(schema_def.get("properties"), dict) else {}
    required = schema_def.get("required") if isinstance(schema_def.get("required"), list) else []
    out: list[dict[str, Any]] = []
    for key, raw_prop in properties.items():
        prop_schema = _inline_data_refs(raw_prop, defs) if defs else raw_prop
        out.append(
            {
                "name": key,
                "required": key in required,
                "defaultValue": get_schema_default_value(prop_schema),
                "schema": prop_schema,
            }
        )
    return out


def compile_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Compile a LibraryJSONSchema dict into a ParamMap dict."""
    param_map: dict[str, Any] = {}
    components = (
        set(schema["properties"].keys())
        if isinstance(schema.get("properties"), dict)
        else None
    )
    defs: dict[str, Any] = {}
    action_names = set(ACTION_DEFS.keys()) | set((schema.get("actions") or {}).keys())
    raw_defs = schema.get("$defs") or {}

    for name, body in raw_defs.items():
        if _RECURSIVE_SCHEMA_RE.match(name):
            continue
        is_data = (name not in components) if components is not None else (name in action_names)
        if is_data:
            defs[f"#/$defs/{name}"] = body

    for name, d in raw_defs.items():
        skip = (name not in components) if components is not None else (f"#/$defs/{name}" in defs)
        if skip or not isinstance(d, dict):
            continue
        param_map[name] = {"params": _compile_params(d, defs)}

    call_defs = dict(BUILTIN_CALLS)
    for name, fn_def in (schema.get("functions") or {}).items():
        if isinstance(fn_def, dict) and isinstance(fn_def.get("params"), dict):
            call_defs[name] = {"kind": "function", "params": _compile_params(fn_def["params"], defs)}
    for name, act_def in (schema.get("actions") or {}).items():
        if isinstance(act_def, dict) and isinstance(act_def.get("params"), dict):
            call_defs[name] = {"kind": "action", "params": _compile_params(act_def["params"], defs)}
    param_map["_call_defs"] = call_defs
    return param_map


def resolve_schema_and_root(
    schema_or_library: Any,
    root_name: str | None = None,
) -> tuple[dict[str, Any], str | None]:
    """Accept a `Library` instance, a `LibrarySpec` dict, or a `LibraryJSONSchema` dict."""
    if hasattr(schema_or_library, "to_json_schema"):
        schema = schema_or_library.to_json_schema()
        resolved_root = root_name if root_name is not None else getattr(schema_or_library, "root", None)
        return schema, resolved_root
    if isinstance(schema_or_library, dict):
        if "schema" in schema_or_library and isinstance(schema_or_library["schema"], dict):
            resolved_root = root_name if root_name is not None else schema_or_library.get("root")
            return schema_or_library["schema"], resolved_root
        return schema_or_library, root_name
    raise TypeError(f"Expected Library, LibrarySpec, or JSON Schema dict; got {type(schema_or_library)!r}")


# ─── Batch & streaming parser classes ────────────────────────────────────────


def parse(text: str, cat: dict[str, Any], root_name: str | None = None) -> dict[str, Any]:
    """Batch-parse a complete OpenUI Lang string in one pass."""
    trimmed = preprocess(text)
    if not trimmed:
        return _empty_result(True)
    closed, was_incomplete = auto_close(trimmed)
    stmts = split(tokenize(closed))
    if not stmts:
        return _empty_result(was_incomplete)

    stmt_map: dict[str, dict[str, Any]] = {}
    for s in stmts:
        expr = parse_expression(s.tokens)
        stmt_map[s.id] = _classify_statement(s, expr)

    typed_stmts = list(stmt_map.values())
    return _build_result(stmt_map, typed_stmts, was_incomplete, len(stmt_map), cat, root_name)


class Parser:
    """Batch parser bound to a compiled library schema."""

    def __init__(self, param_map: dict[str, Any], root_name: str | None = None) -> None:
        self._param_map = param_map
        self._root_name = root_name

    def parse(self, text: str) -> dict[str, Any]:
        return parse(text, self._param_map, self._root_name)


class StreamParser:
    """Incremental chunk-by-chunk streaming parser (spec section 4)."""

    def __init__(self, param_map: dict[str, Any], root_name: str | None = None) -> None:
        self._cat = param_map
        self._root_name = root_name
        self._buf = ""
        self._cleaned = ""
        self._completed_end = 0
        self._completed_stmt_map: dict[str, dict[str, Any]] = {}
        self._completed_count = 0

    def _reset(self) -> None:
        self._buf = ""
        self._cleaned = ""
        self._completed_end = 0
        self._completed_stmt_map.clear()
        self._completed_count = 0

    def _add_stmt(self, text: str) -> None:
        t = text.strip()
        if not t:
            return
        for s in split(tokenize(t)):
            expr = parse_expression(s.tokens)
            stmt = _classify_statement(s, expr)
            self._completed_stmt_map[s.id] = stmt
            self._completed_count += 1

    def _refresh_cleaned(self) -> None:
        nxt = preprocess(self._buf)
        if not nxt.startswith(self._cleaned[: self._completed_end]):
            self._completed_end = 0
            self._completed_stmt_map.clear()
            self._completed_count = 0
        self._cleaned = nxt

    def _scan_new_completed(self) -> int:
        depth = 0
        ternary_depth = 0
        in_str: str | None = None
        esc = False
        stmt_start = self._completed_end
        cleaned = self._cleaned
        n = len(cleaned)

        for i in range(self._completed_end, n):
            c = cleaned[i]
            if esc:
                esc = False
                continue
            if c == "\\" and in_str is not None:
                esc = True
                continue
            if in_str is not None:
                if c == in_str:
                    in_str = None
                continue
            if c in ('"', "'"):
                in_str = c
                continue

            if c in ("(", "[", "{"):
                depth += 1
            elif c in (")", "]", "}"):
                depth = max(0, depth - 1)
            elif c == "?" and depth == 0:
                ternary_depth += 1
            elif c == ":" and depth == 0 and ternary_depth > 0:
                ternary_depth -= 1
            elif c == "\n" and depth <= 0 and ternary_depth <= 0:
                peek = i + 1
                while peek < n and cleaned[peek] in (" ", "\t", "\r", "\n"):
                    peek += 1
                if peek < n and (
                    cleaned[peek] == "?" or (cleaned[peek] == ":" and ternary_depth > 0)
                ):
                    continue
                t = cleaned[stmt_start:i].strip()
                if t:
                    self._add_stmt(t)
                stmt_start = i + 1
                self._completed_end = i + 1

        return stmt_start

    def get_result(self, complete: bool = False) -> dict[str, Any]:
        self._refresh_cleaned()
        pending_start = self._scan_new_completed()
        pending_text = self._cleaned[pending_start:].strip()

        if not pending_text:
            if self._completed_count == 0:
                return _empty_result(True)
            return _build_result(
                self._completed_stmt_map,
                list(self._completed_stmt_map.values()),
                False,
                self._completed_count,
                self._cat,
                self._root_name,
            )

        closed, was_incomplete = auto_close(pending_text)
        stmts = split(tokenize(closed))
        if not stmts:
            if self._completed_count == 0:
                return _empty_result(was_incomplete)
            return _build_result(
                self._completed_stmt_map,
                list(self._completed_stmt_map.values()),
                was_incomplete,
                self._completed_count,
                self._cat,
                self._root_name,
            )

        all_stmt_map = dict(self._completed_stmt_map)
        pending_stmt_ids: set[int] = set()
        for s in stmts:
            # Rule 3 & 7: while streaming (`not complete`), an auto-closed pending statement
            # does not overwrite an earlier completed statement of the same name.
            # At stream end (`complete=True`), final redefinitions win (streaming == parsing).
            if s.id in self._completed_stmt_map and was_incomplete and not complete:
                continue
            expr = parse_expression(s.tokens)
            stmt = _classify_statement(s, expr)
            all_stmt_map[s.id] = stmt
            pending_stmt_ids.add(id(stmt))

        tail_match = None if complete else _TAIL_STATE_RE.search(self._buf)
        tail = tail_match.group(0) if tail_match else None
        tail_name: str | None = None
        if tail and pending_text.endswith(tail):
            prefix = pending_text[: -len(tail)]
            if not re.search(rf"\{tail}(?!\w)", prefix):
                tail_name = tail

        all_typed_stmts = list(all_stmt_map.values())
        return _build_result(
            all_stmt_map,
            all_typed_stmts,
            was_incomplete,
            len(all_stmt_map) if complete else (self._completed_count + len(stmts)),
            self._cat,
            self._root_name,
            (tail_name, pending_stmt_ids) if tail_name else None,
        )

    # Alias for JS-familiar callers
    getResult = get_result

    def push(self, chunk: str, complete: bool = False) -> dict[str, Any]:
        self._buf += chunk
        return self.get_result(complete=complete)

    def set(self, full_text: str, complete: bool = False) -> dict[str, Any]:
        if len(full_text) < len(self._buf) or not full_text.startswith(self._buf):
            self._reset()
        delta = full_text[len(self._buf) :]
        if delta:
            self._buf += delta
        return self.get_result(complete=complete)


def create_parser(schema_or_library: Any, root_name: str | None = None) -> Parser:
    """Create a batch parser from a `Library`, `LibrarySpec`, or JSON Schema dict."""
    schema, resolved_root = resolve_schema_and_root(schema_or_library, root_name)
    return Parser(compile_schema(schema), resolved_root)


def create_streaming_parser(schema_or_library: Any, root_name: str | None = None) -> StreamParser:
    """Create a streaming parser from a `Library`, `LibrarySpec`, or JSON Schema dict."""
    schema, resolved_root = resolve_schema_and_root(schema_or_library, root_name)
    return StreamParser(compile_schema(schema), resolved_root)
