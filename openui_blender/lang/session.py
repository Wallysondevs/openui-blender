"""Reactive QueryManager and RendererSession for OpenUI Lang 1.0."""

from __future__ import annotations

import asyncio
import inspect
import json
from typing import Any, Callable

from .builtins import ACTION_STEPS
from .evaluator import evaluate, evaluate_root
from .library import Library, invoke_callable
from .merge import merge_statements
from .message import parse_response_bundle
from .parser import create_streaming_parser
from .store import Store, create_store, unwrap_field_value
from .types import UNSET, is_action_plan, is_ast_node, is_binding
from .validation import enrich_errors


class ToolNotFoundError(Exception):
    """Raised when a Query or Mutation references an unregistered tool name."""

    def __init__(self, tool_name: str, available_tools: list[str] | None = None) -> None:
        self.tool_name = tool_name
        self.available_tools = list(available_tools or [])
        avail = ", ".join(self.available_tools) or "(none)"
        super().__init__(f'[openui] No handler for tool "{tool_name}". Available: {avail}')


def _stable_stringify(value: Any) -> str:
    def _normalize(val: Any) -> Any:
        if val is UNSET:
            return "__undefined__"
        if isinstance(val, dict):
            return {str(k): _normalize(val[k]) for k in sorted(val.keys(), key=str)}
        if isinstance(val, list):
            return [_normalize(x) for x in val]
        return val

    return json.dumps(_normalize(value), separators=(",", ":"))


def _build_cache_key(tool_name: str, args: Any, deps: Any) -> str:
    deps_key = f"::{_stable_stringify(deps)}" if deps is not None else ""
    return f"{tool_name}::{_stable_stringify(args)}{deps_key}"


def _call_tool_fn(fn: Callable[..., Any], args: dict[str, Any]) -> Any:
    try:
        sig = inspect.signature(fn)
        params = list(sig.parameters.values())
        pos = [
            p
            for p in params
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
        has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params)
        if not pos and not has_varargs and not has_varkw:
            res = fn()
        elif not pos and not has_varargs and has_varkw:
            res = fn(**args)
        else:
            res = fn(args)
    except (ValueError, TypeError):
        res = fn(args)

    if inspect.isawaitable(res):
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop is None:
            return asyncio.run(res)
        return res
    return res


class QueryManager:
    """Synchronous + async-capable Query & Mutation lifecycle manager (spec section 6)."""

    def __init__(
        self,
        get_tool_provider: Callable[[], dict[str, Callable[..., Any]] | None],
        on_change: Callable[[], None] | None = None,
    ) -> None:
        self._get_tools = get_tool_provider
        self._on_change = on_change
        self._queries: dict[str, dict[str, Any]] = {}
        self._mutations: dict[str, dict[str, Any]] = {}
        self._cache: dict[str, dict[str, Any]] = {}
        self._statements: list[dict[str, Any]] = []
        self._eval_ctx: dict[str, Any] | None = None
        self._seen: dict[str, dict[str, Any]] = {}
        self._nodes: dict[str, dict[str, Any]] = {}
        self._pending_tasks: list[asyncio.Task[Any]] = []

    def _get_data(self, sid: str) -> Any:
        q = self._queries.get(sid)
        if not q:
            return UNSET
        entry = self._cache.get(q["cacheKey"])
        data = entry["data"] if entry else UNSET
        if data is not UNSET or not q.get("prevCacheKey"):
            return data
        prev_entry = self._cache.get(q["prevCacheKey"])
        return prev_entry["data"] if prev_entry else UNSET

    def get_result(self, sid: str) -> Any:
        q = self._queries.get(sid)
        if not q:
            return None
        data = self._get_data(sid)
        return data if data is not UNSET else q["defaults"]

    def get_mutation_result(self, sid: str) -> dict[str, Any] | None:
        m = self._mutations.get(sid)
        return m["result"] if m else None

    def get_errors(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for q in self._queries.values():
            if q.get("error"):
                out.append(q["error"])
        for m in self._mutations.values():
            if m.get("error"):
                out.append(m["error"])
        return out

    def _cleanup_cache(self, cache_key: str) -> None:
        for q in self._queries.values():
            if q["cacheKey"] == cache_key or q.get("prevCacheKey") == cache_key:
                return
        self._cache.pop(cache_key, None)

    def _to_query_node(self, stmt: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
        tool_name = str(evaluate(stmt["toolAST"], ctx)) if stmt.get("toolAST") else ""
        deps: dict[str, Any] = {}
        for ref in stmt.get("deps") or []:
            deps[ref] = ctx["getState"](ref)
        return {
            "statementId": stmt["statementId"],
            "toolName": tool_name,
            "args": evaluate(stmt["argsAST"], ctx) if stmt.get("argsAST") else None,
            "defaults": evaluate(stmt["defaultsAST"], ctx) if stmt.get("defaultsAST") else None,
            "deps": deps if deps else None,
            "complete": stmt.get("complete", True),
            "waitFor": stmt.get("waitFor"),
        }

    def _build_node(self, stmt: dict[str, Any]) -> dict[str, Any]:
        assert self._eval_ctx is not None
        reads: dict[str, Any] = {}
        for wid in stmt.get("waitFor") or []:
            reads[wid] = self._get_data(wid)
        node = self._to_query_node(stmt, self._eval_ctx)
        self._seen[stmt["statementId"]] = reads
        self._nodes[stmt["statementId"]] = node
        return node

    def evaluate_statements(
        self,
        statements: list[dict[str, Any]],
        context: dict[str, Any],
        blocked_ids: set[str] | None = None,
    ) -> None:
        self._statements = [s for s in statements if s["statementId"] not in (blocked_ids or set())]
        # Keep cycle queries registered with defaults only so references read their defaults
        for s in statements:
            if blocked_ids and s["statementId"] in blocked_ids:
                defaults = evaluate(s["defaultsAST"], context) if s.get("defaultsAST") else None
                self._queries[s["statementId"]] = {
                    "toolName": "",
                    "args": None,
                    "defaults": defaults,
                    "cacheKey": f"__cycle__::{s['statementId']}",
                    "loading": False,
                    "everFetched": False,
                    "waiting": True,
                }
        self._eval_ctx = context
        self._nodes.clear()
        self._seen.clear()
        built = [self._build_node(s) for s in self._statements]
        self._apply_nodes(built, keep_ids=blocked_ids or set())
        self._reevaluate_readers()

    def _reevaluate_readers(self) -> None:
        if not self._eval_ctx:
            return
        for _ in range(len(self._statements) + 1):
            stale = [
                s
                for s in self._statements
                if any(
                    self._get_data(wid) is not self._seen.get(s["statementId"], {}).get(wid, UNSET)
                    for wid in (s.get("waitFor") or [])
                )
            ]
            if not stale:
                return
            stale_ids = {s["statementId"] for s in stale}
            next_nodes = [
                self._build_node(s) if s["statementId"] in stale_ids else self._nodes[s["statementId"]]
                for s in self._statements
            ]
            self._apply_nodes(next_nodes)

    def _apply_nodes(self, query_nodes: list[dict[str, Any]], keep_ids: set[str] | None = None) -> None:
        active = {n["statementId"] for n in query_nodes} | (keep_ids or set())
        for sid in list(self._queries.keys()):
            if sid not in active:
                q = self._queries.pop(sid)
                self._cleanup_cache(q["cacheKey"])
                if q.get("prevCacheKey"):
                    self._cleanup_cache(q["prevCacheKey"])

        tools = self._get_tools()
        for node in query_nodes:
            if not node.get("complete", True):
                continue
            sid = node["statementId"]
            ckey = _build_cache_key(node["toolName"], node["args"], node["deps"])
            existing = self._queries.get(sid)
            if existing:
                if existing["cacheKey"] != ckey:
                    existing["prevCacheKey"] = existing["cacheKey"]
                existing["toolName"] = node["toolName"]
                existing["args"] = node["args"]
                existing["defaults"] = node["defaults"]
                existing["cacheKey"] = ckey
            else:
                self._queries[sid] = {
                    "toolName": node["toolName"],
                    "args": node["args"],
                    "defaults": node["defaults"],
                    "cacheKey": ckey,
                    "loading": False,
                    "everFetched": False,
                }

            q = self._queries[sid]
            q["waitFor"] = node.get("waitFor")
            q["waiting"] = any(self._get_data(dep) is UNSET for dep in (node.get("waitFor") or []))
            if q["waiting"]:
                continue

            entry = self._cache.get(ckey)
            settled = entry is not None and (entry["data"] is not UNSET or entry.get("failed"))
            if tools is not None and not settled and not (entry and entry.get("inFlight")):
                self._execute_fetch(ckey, sid)

    def _execute_fetch(self, cache_key: str, statement_id: str) -> None:
        tools = self._get_tools()
        if tools is None:
            return
        q = self._queries.get(statement_id)
        if not q:
            return

        tool_name = q["toolName"]
        args = q["args"] if isinstance(q["args"], dict) else {}
        entry = self._cache.setdefault(cache_key, {"data": UNSET, "inFlight": True})
        entry["inFlight"] = True
        q["loading"] = True

        def _finish_ok(data: Any) -> None:
            cur = self._queries.get(statement_id)
            entry["inFlight"] = False
            if not cur or cur["cacheKey"] != cache_key:
                return
            entry["data"] = None if data is None else data
            entry["failed"] = False
            cur["everFetched"] = True
            cur["loading"] = False
            for oq in self._queries.values():
                if oq["cacheKey"] == cache_key:
                    oq.pop("error", None)
            if cur.get("prevCacheKey") and cur["prevCacheKey"] != cache_key:
                prev_k = cur.pop("prevCacheKey")
                self._cleanup_cache(prev_k)
            self._reevaluate_readers()
            if self._on_change:
                self._on_change()

        def _finish_err(exc: Exception) -> None:
            entry["inFlight"] = False
            cur = self._queries.get(statement_id)
            if cur:
                cur["loading"] = False
            if isinstance(exc, ToolNotFoundError):
                failure: dict[str, Any] = {
                    "code": "tool-not-found",
                    "message": f'Query tool "{tool_name}" not found',
                }
                if exc.available_tools:
                    failure["hint"] = f"Available tools: {', '.join(exc.available_tools)}"
            else:
                failure = {
                    "code": "tool-error",
                    "message": f'Query "{tool_name}" failed: {exc}',
                }
            for osid, oq in self._queries.items():
                if oq["cacheKey"] == cache_key:
                    oq["error"] = {
                        "source": "query",
                        "statementId": osid,
                        "component": "Query",
                        "toolName": tool_name,
                        **failure,
                    }
                    entry["failed"] = True
            self._reevaluate_readers()
            if self._on_change:
                self._on_change()

        try:
            fn = tools.get(tool_name)
            if fn is None:
                raise ToolNotFoundError(tool_name, list(tools.keys()))
            res = _call_tool_fn(fn, args)
            if inspect.isawaitable(res):
                async def _await_fetch() -> None:
                    try:
                        awaited = await res
                        _finish_ok(awaited)
                    except Exception as e:
                        _finish_err(e)

                self._pending_tasks.append(asyncio.create_task(_await_fetch()))
            else:
                _finish_ok(res)
        except Exception as exc:
            _finish_err(exc)

    def invalidate(self, statement_ids: list[str] | None = None) -> None:
        tools = self._get_tools()
        if tools is None:
            return
        targets = (
            [sid for sid in statement_ids if sid in self._queries]
            if statement_ids
            else list(self._queries.keys())
        )
        for sid in targets:
            q = self._queries.get(sid)
            if not q or q.get("waiting"):
                continue
            self._execute_fetch(q["cacheKey"], sid)

    def register_mutations(self, nodes: list[dict[str, Any]]) -> None:
        active = {n["statementId"] for n in nodes}
        for sid in list(self._mutations.keys()):
            if sid not in active:
                del self._mutations[sid]
        for node in nodes:
            sid = node["statementId"]
            existing = self._mutations.get(sid)
            if existing:
                if existing["toolName"] != node["toolName"]:
                    existing["toolName"] = node["toolName"]
                    existing["result"] = {"status": "idle", "data": None, "error": None}
                    existing.pop("error", None)
            else:
                self._mutations[sid] = {
                    "toolName": node["toolName"],
                    "result": {"status": "idle", "data": None, "error": None},
                }

    def fire_mutation(self, statement_id: str, evaluated_args: dict[str, Any]) -> bool | Any:
        tools = self._get_tools()
        if tools is None:
            return False
        m = self._mutations.get(statement_id)
        if not m or m["result"].get("status") == "loading":
            return False

        tool_name = m["toolName"]
        m["result"] = {"status": "loading", "data": None, "error": None}

        def _ok(data: Any) -> bool:
            m["result"] = {"status": "success", "data": data, "error": None}
            m.pop("error", None)
            if self._on_change:
                self._on_change()
            return True

        def _err(exc: Exception) -> bool:
            msg = str(exc)
            m["result"] = {"status": "error", "data": None, "error": msg}
            if isinstance(exc, ToolNotFoundError):
                err_obj: dict[str, Any] = {
                    "source": "mutation",
                    "code": "tool-not-found",
                    "message": f'Mutation tool "{tool_name}" not found',
                    "statementId": statement_id,
                    "component": "Mutation",
                    "toolName": tool_name,
                }
                if exc.available_tools:
                    err_obj["hint"] = f"Available tools: {', '.join(exc.available_tools)}"
                m["error"] = err_obj
            else:
                m["error"] = {
                    "source": "mutation",
                    "code": "tool-error",
                    "message": f'Mutation "{tool_name}" failed: {msg}',
                    "statementId": statement_id,
                    "component": "Mutation",
                    "toolName": tool_name,
                }
            if self._on_change:
                self._on_change()
            return False

        try:
            fn = tools.get(tool_name)
            if fn is None:
                raise ToolNotFoundError(tool_name, list(tools.keys()))
            res = _call_tool_fn(fn, evaluated_args)
            if inspect.isawaitable(res):
                async def _await_mut() -> bool:
                    try:
                        data = await res
                        return _ok(data)
                    except Exception as e:
                        return _err(e)

                return _await_mut()
            return _ok(res)
        except Exception as exc:
            return _err(exc)

    async def settle(self) -> None:
        while self._pending_tasks:
            tasks = list(self._pending_tasks)
            self._pending_tasks.clear()
            await asyncio.gather(*tasks, return_exceptions=True)


class RendererSession:
    """Stateful OpenUI Lang 1.0 runtime session managing streaming, reactive state, queries, and actions."""

    def __init__(
        self,
        library: Library,
        store: Store | None = None,
        tool_provider: dict[str, Callable[..., Any]] | None = None,
        custom_actions: dict[str, Callable[..., Any]] | None = None,
        on_to_assistant: Callable[..., None] | None = None,
        on_open_url: Callable[[str], None] | None = None,
        on_action: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.library = library
        self.store: Store = store if store is not None else create_store()
        self.tool_provider = tool_provider
        self.custom_actions = custom_actions or {}
        self.on_to_assistant = on_to_assistant
        self.on_open_url = on_open_url
        self.on_action = on_action

        self.source_text: str = ""
        self._is_streaming: bool = False
        self._patching: bool = False
        self._pre_patch_source: str = ""

        self._schema = library.to_json_schema()
        self._functions = library.get_runtime_functions()
        self._stream_parser = create_streaming_parser(self._schema, library.root)
        self._last_parse_result: dict[str, Any] | None = None
        self._last_parse_error: dict[str, Any] | None = None
        self._reentering: bool = False

        self.query_manager = QueryManager(
            get_tool_provider=lambda: self.tool_provider,
            on_change=self._on_reactive_change,
        )
        self._eval_ctx: dict[str, Any] = {
            "getState": lambda name: unwrap_field_value(self.store.get(name)),
            "resolveRef": self._resolve_runtime_ref,
            "functions": self._functions,
            "actions": self._schema.get("actions"),
        }
        self._unsubscribe_store = self.store.subscribe(self._on_store_change)
        self._latest_frame: dict[str, Any] = {
            "root": None,
            "meta": {
                "incomplete": True,
                "unresolved": [],
                "orphaned": [],
                "statementCount": 0,
                "errors": [],
            },
            "errors": [],
            "is_streaming": False,
            "state": self.store.snapshot(),
        }

    @property
    def evaluation_context(self) -> dict[str, Any]:
        return self._eval_ctx

    def _resolve_runtime_ref(self, name: str) -> Any:
        mut = self.query_manager.get_mutation_result(name)
        if mut is not None:
            return mut
        if self._is_streaming and self._last_parse_result is not None:
            for q in self._last_parse_result.get("queryStatements") or []:
                if q["statementId"] == name:
                    return evaluate(q["defaultsAST"], self._eval_ctx) if q.get("defaultsAST") else None
            for m in self._last_parse_result.get("mutationStatements") or []:
                if m["statementId"] == name:
                    return {"status": "idle", "data": None, "error": None}
        res = self.query_manager.get_result(name)
        if res is not None:
            return res
        # Fallback before queries sync or when tool_provider is None
        if self._last_parse_result is not None:
            for q in self._last_parse_result.get("queryStatements") or []:
                if q["statementId"] == name:
                    return evaluate(q["defaultsAST"], self._eval_ctx) if q.get("defaultsAST") else None
            for m in self._last_parse_result.get("mutationStatements") or []:
                if m["statementId"] == name:
                    return {"status": "idle", "data": None, "error": None}
        return None

    def _cycle_query_ids(self, parse_result: dict[str, Any]) -> set[str]:
        cycle_ids: set[str] = set()
        for err in (parse_result.get("meta") or {}).get("errors") or []:
            if err.get("code") == "query-cycle":
                # Any query involved in a cycle must not execute
                if err.get("statementId"):
                    cycle_ids.add(err["statementId"])
        if not cycle_ids:
            return set()
        # Collect full strongly-dependent cycle members via parser cycle detection
        queries = parse_result.get("queryStatements") or []
        reads = {q["statementId"]: set(q.get("waitFor") or []) for q in queries}
        changed = True
        while changed:
            changed = False
            for qid, deps in reads.items():
                if qid not in cycle_ids and deps and (deps & cycle_ids):
                    # Note: a query reading a cycle query waits forever and never runs either
                    cycle_ids.add(qid)
                    changed = True
        return cycle_ids

    def _on_store_change(self) -> None:
        if self._reentering or self._is_streaming or self._last_parse_result is None:
            return
        self._reentering = True
        try:
            cycle_ids = self._cycle_query_ids(self._last_parse_result)
            self.query_manager.evaluate_statements(
                self._last_parse_result.get("queryStatements") or [],
                self._eval_ctx,
                blocked_ids=cycle_ids,
            )
            self._rebuild_frame()
        finally:
            self._reentering = False

    def _on_reactive_change(self) -> None:
        if self._last_parse_result is not None and not self._is_streaming:
            self._rebuild_frame()

    def _rebuild_frame(self) -> dict[str, Any]:
        pr = self._last_parse_result
        runtime_errors: list[dict[str, Any]] = []
        evaluated_root: dict[str, Any] | None = None

        if pr is not None and (pr.get("root") is not None or pr.get("rootExpression") is not None):
            evaluated_root = evaluate_root(
                pr,
                {
                    "ctx": self._eval_ctx,
                    "library": self.library,
                    "store": self.store,
                    "errors": runtime_errors,
                },
            )

        errors_list: list[dict[str, Any]] = []
        if not self._is_streaming:
            if self._last_parse_error is not None:
                errors_list.append(self._last_parse_error)
            elif self.source_text.strip() and (not pr or pr["meta"]["statementCount"] == 0):
                errors_list.append(
                    {
                        "source": "parser",
                        "code": "parse-failed",
                        "message": "Response could not be parsed as valid openui-lang",
                        "hint": f"Start with root = {self.library.root or 'Root'}(...)",
                    }
                )
            if pr and pr["meta"]["errors"]:
                errors_list.extend(
                    enrich_errors(
                        pr["meta"]["errors"],
                        self._schema,
                        list(self.library.components.keys()),
                    )
                )
            errors_list.extend(runtime_errors)
            errors_list.extend(self.query_manager.get_errors())

        meta = (
            dict(pr["meta"])
            if pr is not None
            else {
                "incomplete": True,
                "unresolved": [],
                "orphaned": [],
                "statementCount": 0,
                "errors": [],
            }
        )

        self._latest_frame = {
            "root": evaluated_root,
            "meta": meta,
            "errors": errors_list,
            "is_streaming": self._is_streaming,
            "state": self.store.snapshot(),
        }
        return self._latest_frame

    def evaluate(self) -> dict[str, Any]:
        """Re-evaluate the current AST against the latest `store` and query state."""
        return self._rebuild_frame()

    def update(self, source_text: str, is_streaming: bool = False) -> dict[str, Any]:
        """Parse and evaluate `source_text` (incrementally when `is_streaming=True`)."""
        self._patching = False
        return self._update_internal(source_text, is_streaming)

    def _update_internal(self, source_text: str, is_streaming: bool) -> dict[str, Any]:
        self.source_text = source_text
        self._is_streaming = is_streaming

        bundle = parse_response_bundle(source_text, streaming=is_streaming)
        effective_streaming = is_streaming or not bundle["complete"] or bool(bundle["error"])
        self._is_streaming = effective_streaming

        self._last_parse_error = (
            {"source": "parser", "code": "parse-failed", "message": bundle["error"]}
            if bundle["error"]
            else None
        )

        program = bundle["program"]
        if not program:
            self._last_parse_result = None
            return self._rebuild_frame()

        try:
            pr = self._stream_parser.set(program, complete=not effective_streaming)
            self._last_parse_result = pr
        except Exception as exc:
            self._last_parse_result = None
            self._last_parse_error = {
                "source": "parser",
                "code": "parse-exception",
                "message": f"Parser crashed: {exc}",
            }
            return self._rebuild_frame()

        self._reentering = True
        try:
            self.store.seed_defaults(pr.get("stateDeclarations") or {})
            if not effective_streaming:
                mut_nodes = [
                    {
                        "statementId": mn["statementId"],
                        "toolName": str(evaluate(mn["toolAST"], self._eval_ctx))
                        if mn.get("toolAST")
                        else "",
                    }
                    for mn in (pr.get("mutationStatements") or [])
                ]
                self.query_manager.register_mutations(mut_nodes)
                cycle_ids = self._cycle_query_ids(pr)
                self.query_manager.evaluate_statements(
                    pr.get("queryStatements") or [],
                    self._eval_ctx,
                    blocked_ids=cycle_ids,
                )
        finally:
            self._reentering = False

        return self._rebuild_frame()

    def apply_patch(self, patch_text: str, is_streaming: bool = False) -> dict[str, Any]:
        """Merge incremental OpenUI Lang `patch_text` into `source_text` and re-evaluate."""
        if is_streaming:
            if not self._patching:
                self._pre_patch_source = self.source_text
                self._patching = True
            preview = merge_statements(self._pre_patch_source, patch_text, gc=False)
            res = self._update_internal(preview, is_streaming=True)
            self._patching = True
            return res

        base = self._pre_patch_source if self._patching else self.source_text
        self._patching = False
        self._pre_patch_source = ""
        merged = merge_statements(base, patch_text, gc=True)
        return self._update_internal(merged, is_streaming=False)

    # ─── Form & Two-Way Binding Helpers ──────────────────────────────────────

    def get_field_value(self, form_name: str | None, name: str) -> Any:
        if not form_name:
            return unwrap_field_value(self.store.get(name))
        form_data = self.store.get(form_name)
        if not isinstance(form_data, dict):
            return None
        return unwrap_field_value(form_data.get(name))

    def set_field_value(
        self,
        form_name: str | None,
        component_type: str | None,
        name: str,
        value: Any,
    ) -> None:
        wrapped = {"value": value, "componentType": component_type}
        if not form_name:
            self.store.set(name, wrapped)
        else:
            raw = self.store.get(form_name)
            form_data = dict(raw) if isinstance(raw, dict) else {}
            form_data[name] = wrapped
            self.store.set(form_name, form_data)

    def get_form_payload(self, form_name: str | None = None) -> dict[str, Any]:
        if form_name:
            raw = self.store.get(form_name)
            if isinstance(raw, dict):
                return {form_name: raw}
        return self.store.snapshot()

    def set_binding(self, binding_or_name: Any, new_value: Any) -> None:
        """Write a user input change to a `$binding` descriptor or `$variable` name."""
        if is_binding(binding_or_name):
            target = binding_or_name["$binding"]
            expr = binding_or_name.get("expr")
            if is_ast_node(expr):
                val = evaluate(expr, {**self._eval_ctx, "extraScope": {"$value": new_value}})
            else:
                val = new_value
            self.store.set(target, val)
        elif isinstance(binding_or_name, str):
            self.store.set(binding_or_name, new_value)

    # ─── Action Execution ────────────────────────────────────────────────────

    def _emit_event(
        self,
        events: list[dict[str, Any]],
        event_type: str,
        params: dict[str, Any],
        human_message: str,
        form_name: str | None,
    ) -> dict[str, Any]:
        ev: dict[str, Any] = {
            "type": event_type,
            "params": params,
            "humanFriendlyMessage": human_message,
            "formState": self.get_form_payload(form_name),
        }
        if form_name is not None:
            ev["formName"] = form_name
        events.append(ev)

        if self.on_action:
            self.on_action(ev)

        if event_type == "continue_conversation" and self.on_to_assistant is not None:
            ctx_val = params.get("context")
            try:
                sig = inspect.signature(self.on_to_assistant)
                pos = [
                    p
                    for p in sig.parameters.values()
                    if p.kind
                    in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
                ]
                has_varargs = any(
                    p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values()
                )
                if len(pos) == 1 and not has_varargs:
                    self.on_to_assistant(human_message)
                elif len(pos) >= 3:
                    self.on_to_assistant(human_message, ctx_val, ev["formState"])
                else:
                    self.on_to_assistant(human_message, ctx_val)
            except (ValueError, TypeError):
                self.on_to_assistant(human_message, ctx_val)
        elif event_type == "open_url" and self.on_open_url is not None:
            self.on_open_url(str(params.get("url", "")))

        return ev

    def trigger_action(
        self,
        action_value: Any = None,
        form_name: str | None = None,
        label: str = "",
    ) -> list[dict[str, Any]]:
        """Execute an `ActionPlan`, legacy action dict, or default button action synchronously."""
        events: list[dict[str, Any]] = []

        # Legacy action config `{ type, params, url?, context? }`
        if isinstance(action_value, dict) and not is_action_plan(action_value):
            act_type = action_value.get("type") or "continue_conversation"
            schema_actions = self._schema.get("actions") or {}
            if act_type in schema_actions:
                return events
            params = dict(action_value.get("params") or {})
            if "url" in action_value and action_value["url"]:
                params["url"] = action_value["url"]
            if "context" in action_value and action_value["context"] is not None:
                params["context"] = action_value["context"]
            self._emit_event(events, act_type, params, label, form_name)
            self._rebuild_frame()
            return events

        # ActionPlan `{ steps: [...] }`
        if is_action_plan(action_value):
            for step in action_value["steps"]:
                stype = step.get("type")
                if stype == ACTION_STEPS["Run"]:
                    sid = step["statementId"]
                    if step.get("refType") == "mutation":
                        mut_stmts = (
                            (self._last_parse_result or {}).get("mutationStatements") or []
                        )
                        mn = next((m for m in mut_stmts if m["statementId"] == sid), None)
                        eval_args = (
                            evaluate(mn["argsAST"], self._eval_ctx)
                            if (mn and mn.get("argsAST"))
                            else {}
                        )
                        if not isinstance(eval_args, dict):
                            eval_args = {}
                        ok = self.query_manager.fire_mutation(sid, eval_args)
                        if inspect.isawaitable(ok):
                            # Run awaitable mutation if outside loop or schedule
                            try:
                                asyncio.get_running_loop()
                                # Cannot synchronously await inside running loop; use trigger_action_async
                                asyncio.create_task(ok)
                            except RuntimeError:
                                ok = asyncio.run(ok)
                        if not ok:
                            break
                    else:
                        self.query_manager.invalidate([sid])
                elif stype == ACTION_STEPS["ToAssistant"]:
                    params = {"context": step["context"]} if "context" in step else {}
                    self._emit_event(
                        events,
                        "continue_conversation",
                        params,
                        step.get("message", ""),
                        form_name,
                    )
                elif stype == ACTION_STEPS["OpenUrl"]:
                    self._emit_event(
                        events,
                        "open_url",
                        {"url": step.get("url", "")},
                        "",
                        form_name,
                    )
                elif stype == "custom_action":
                    aname = step["name"]
                    aparams = dict(step.get("params") or {})
                    self._emit_event(events, aname, aparams, "", form_name)
                    if aname in self.custom_actions:
                        pnames = self.library.get_action_param_names(aname)
                        invoke_callable(self.custom_actions[aname], aparams, pnames)
                elif stype == ACTION_STEPS["Set"]:
                    val_ast = step.get("valueAST")
                    if val_ast is not None:
                        val = evaluate(val_ast, self._eval_ctx)
                        self.store.set(step["target"], val)
                elif stype == ACTION_STEPS["Reset"]:
                    decls = (self._last_parse_result or {}).get("stateDeclarations") or {}
                    for target in step.get("targets") or []:
                        self.store.set(target, decls.get(target, None), pristine=True)

            self._rebuild_frame()
            return events

        # Default action when button has no explicit action prop
        if action_value is None:
            self._emit_event(events, "continue_conversation", {}, label, form_name)
            self._rebuild_frame()
        return events

    async def trigger_action_async(
        self,
        action_value: Any = None,
        form_name: str | None = None,
        label: str = "",
    ) -> list[dict[str, Any]]:
        """Async variant of `trigger_action` for async `tool_provider` coroutines."""
        events: list[dict[str, Any]] = []
        if not is_action_plan(action_value):
            return self.trigger_action(action_value, form_name=form_name, label=label)

        for step in action_value["steps"]:
            stype = step.get("type")
            if stype == ACTION_STEPS["Run"]:
                sid = step["statementId"]
                if step.get("refType") == "mutation":
                    mut_stmts = (self._last_parse_result or {}).get("mutationStatements") or []
                    mn = next((m for m in mut_stmts if m["statementId"] == sid), None)
                    eval_args = (
                        evaluate(mn["argsAST"], self._eval_ctx)
                        if (mn and mn.get("argsAST"))
                        else {}
                    )
                    if not isinstance(eval_args, dict):
                        eval_args = {}
                    ok = self.query_manager.fire_mutation(sid, eval_args)
                    if inspect.isawaitable(ok):
                        ok = await ok
                    if not ok:
                        break
                else:
                    self.query_manager.invalidate([sid])
                    await self.query_manager.settle()
            elif stype == ACTION_STEPS["ToAssistant"]:
                params = {"context": step["context"]} if "context" in step else {}
                self._emit_event(
                    events, "continue_conversation", params, step.get("message", ""), form_name
                )
            elif stype == ACTION_STEPS["OpenUrl"]:
                self._emit_event(events, "open_url", {"url": step.get("url", "")}, "", form_name)
            elif stype == "custom_action":
                aname = step["name"]
                aparams = dict(step.get("params") or {})
                self._emit_event(events, aname, aparams, "", form_name)
                if aname in self.custom_actions:
                    pnames = self.library.get_action_param_names(aname)
                    invoke_callable(self.custom_actions[aname], aparams, pnames)
            elif stype == ACTION_STEPS["Set"]:
                val_ast = step.get("valueAST")
                if val_ast is not None:
                    val = evaluate(val_ast, self._eval_ctx)
                    self.store.set(step["target"], val)
                    await self.query_manager.settle()
            elif stype == ACTION_STEPS["Reset"]:
                decls = (self._last_parse_result or {}).get("stateDeclarations") or {}
                for target in step.get("targets") or []:
                    self.store.set(target, decls.get(target, None), pristine=True)
                await self.query_manager.settle()

        self._rebuild_frame()
        return events

    def dispose(self) -> None:
        self._unsubscribe_store()
        self.store.dispose()
