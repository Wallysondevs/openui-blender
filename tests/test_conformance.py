"""Official OpenUI 1.0 Conformance Suite runner (all 58 Level 1 + Level 2 fixtures)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
from typing import Any
import unittest

from openui_blender.lang import (
    Library,
    RendererSession,
    create_parser,
    create_store,
    create_streaming_parser,
    evaluate,
    evaluate_root,
    is_action_plan,
    is_binding,
    is_element_node,
    json_to_openui,
    merge_statements,
    parse_structured_rules,
    validate_field_value,
)

DEFAULT_FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "1.0"
FIXTURES_DIR = Path(os.environ.get("OPENUI_FIXTURES", str(DEFAULT_FIXTURES_DIR)))


def _json_norm(v: Any) -> Any:
    return json.loads(json.dumps(v))


def _same(a: Any, b: Any) -> bool:
    return _json_norm(a) == _json_norm(b) and type(_json_norm(a)) is type(_json_norm(b))


def _deep_equal(a: Any, b: Any) -> bool:
    """Strict JSON value equality (distinguishing bool from int/float!)."""
    na = _json_norm(a)
    nb = _json_norm(b)
    return _strict_eq(na, nb)


def _strict_eq(a: Any, b: Any) -> bool:
    if type(a) is not type(b):
        # Allow int/float numeric equality (e.g., 1 vs 1.0), never bool vs int
        if (
            not isinstance(a, bool)
            and not isinstance(b, bool)
            and isinstance(a, (int, float))
            and isinstance(b, (int, float))
        ):
            return a == b
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(_strict_eq(x, y) for x, y in zip(a, b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_strict_eq(a[k], b[k]) for k in a.keys())
    return a == b


def _load_fixture_library() -> tuple[dict[str, Any], Library, dict[str, list[str]]]:
    spec = json.loads((FIXTURES_DIR / "library.json").read_text(encoding="utf-8"))
    lib = Library.from_spec(
        spec,
        custom_functions={
            "Upper": lambda text: ("" if text is None else str(text)).upper(),
        },
    )
    schema_actions = (spec.get("schema") or {}).get("actions") or {}
    action_params = {
        name: list(((act.get("params") or {}).get("properties") or {}).keys())
        for name, act in schema_actions.items()
    }
    return spec, lib, action_params


def _summarize_action(
    step: dict[str, Any],
    ev_ast: Any,
    action_params: dict[str, list[str]],
) -> dict[str, Any]:
    stype = step.get("type")
    if stype == "continue_conversation":
        ctx = step.get("context")
        return {
            "action": "ToAssistant",
            "args": [step.get("message")] if ctx is None else [step.get("message"), ctx],
        }
    if stype == "open_url":
        return {"action": "OpenUrl", "args": [step.get("url")]}
    if stype == "set":
        val = ev_ast(step.get("valueAST")) if step.get("valueAST") is not None else None
        return {"action": "Set", "args": [step.get("target"), val]}
    if stype == "reset":
        return {"action": "Reset", "args": step.get("targets")}
    if stype == "run":
        return {"action": "Run", "args": [step.get("statementId")]}
    aname = step.get("name", "")
    params = step.get("params") or {}
    keys = action_params.get(aname) or list(params.keys())
    return {
        "action": aname,
        "args": [_summarize(params.get(k), ev_ast, action_params) for k in keys],
    }


def _summarize(val: Any, ev_ast: Any, action_params: dict[str, list[str]]) -> Any:
    if val is None or not isinstance(val, (dict, list)):
        return val
    if isinstance(val, list):
        return [_summarize(x, ev_ast, action_params) for x in val]
    if is_element_node(val):
        props = {}
        for k, pv in val["props"].items():
            s = _summarize(pv, ev_ast, action_params)
            if s is not None:
                props[k] = s
        return {"type": val["typeName"], "props": props}
    if is_action_plan(val):
        return {
            "actions": [
                _summarize_action(s, ev_ast, action_params) for s in val.get("steps", [])
            ]
        }
    if is_binding(val):
        return {"$binding": val["$binding"]}
    return {k: _summarize(pv, ev_ast, action_params) for k, pv in val.items()}


def _evaluate_program_result(
    result: dict[str, Any],
    library: Library,
    action_params: dict[str, list[str]],
) -> dict[str, Any]:
    store = create_store()
    store.seed_defaults(result.get("stateDeclarations") or {})
    schema = library.to_json_schema()
    functions = library.get_runtime_functions()

    def _resolve_ref(name: str) -> Any:
        for q in result.get("queryStatements") or []:
            if q["statementId"] == name:
                return evaluate(q["defaultsAST"], ctx) if q.get("defaultsAST") else None
        for m in result.get("mutationStatements") or []:
            if m["statementId"] == name:
                return {"status": "idle", "data": None, "error": None}
        return None

    ctx = {
        "getState": lambda name: store.get(name),
        "resolveRef": _resolve_ref,
        "functions": functions,
        "actions": schema.get("actions"),
    }
    runtime_errors: list[dict[str, Any]] = []
    tree = evaluate_root(
        result,
        {"ctx": ctx, "library": library, "store": store, "errors": runtime_errors},
    )
    error_objects = [
        {
            "source": "parser",
            **e,
            **({"path": e["path"]} if e.get("path") else {"path": None}),
        }
        for e in result["meta"]["errors"]
    ]
    for eo in error_objects:
        if eo.get("path") is None:
            eo.pop("path", None)
    error_objects.extend(runtime_errors)

    return {
        "tree": tree,
        "root": _summarize(tree, lambda ast: evaluate(ast, ctx), action_params),
        "errors": [
            {"code": eo["code"], "statementId": eo.get("statementId")} for eo in error_objects
        ],
        "errorObjects": error_objects,
        "unresolved": result["meta"]["unresolved"],
        "orphans": result["meta"]["orphaned"],
        "incomplete": result["meta"]["incomplete"],
        "state": _json_norm(result.get("stateDeclarations") or {}),
    }


def _claims(expected_list: list[dict[str, Any]], actual_list: list[dict[str, Any]]) -> bool:
    pool = list(actual_list)
    ordered = sorted(expected_list, key=lambda e: len(e), reverse=True)
    for exp in ordered:
        matched_idx = -1
        for idx, act in enumerate(pool):
            if all(_deep_equal(v, act.get(k, None)) for k, v in exp.items()):
                matched_idx = idx
                break
        if matched_idx == -1:
            return False
        pool.pop(matched_idx)
    return True


def _as_set(xs: Any) -> Any:
    return sorted(set(xs)) if isinstance(xs, list) else xs


COMPARE_RULES = {
    "root": _deep_equal,
    "errors": lambda w, g: len(w) == len(g) and _claims(w, g),
    "unresolved": lambda w, g: _deep_equal(_as_set(w), _as_set(g)),
    "orphans": lambda w, g: _deep_equal(_as_set(w), _as_set(g)),
    "incomplete": _deep_equal,
    "state": _deep_equal,
    "statements": _deep_equal,
    "errorObjects": _claims,
}
OPTIONAL_KEYS = {"state", "statements", "errorObjects"}


def _check_case(
    case_id: str,
    expected: dict[str, Any],
    result: dict[str, Any],
    spec: dict[str, Any],
    library: Library,
    action_params: dict[str, list[str]],
    statements: list[str] | None = None,
) -> list[str]:
    actual = {
        **_evaluate_program_result(result, library, action_params),
        "statements": statements,
    }
    diffs: list[str] = []
    for key, comparator in COMPARE_RULES.items():
        if key not in expected and key in OPTIONAL_KEYS:
            continue
        if not comparator(expected.get(key), actual.get(key)):
            diffs.append(
                f"{key}: expected {json.dumps(expected.get(key))}, got {json.dumps(actual.get(key))}"
            )

    if "-roundtrip-" in case_id and actual.get("tree") is not None:
        serialized = json_to_openui(actual["tree"], library)
        reparsed = create_parser(spec["schema"], spec["root"]).parse(serialized)
        again_root = _evaluate_program_result(reparsed, library, action_params)["root"]
        if not _deep_equal(again_root, expected.get("root")):
            diffs.append(f"roundtrip: {serialized!r} parsed to {json.dumps(again_root)}")
    return diffs


def _run_program_case(
    case_id: str,
    files: dict[str, str],
    spec: dict[str, Any],
    library: Library,
    action_params: dict[str, list[str]],
) -> list[str]:
    expected = json.loads(files["expected.json"])
    batch_parser = create_parser(spec["schema"], spec["root"])

    if "chunks.json" in files:
        chunks: list[str] = json.loads(files["chunks.json"])
        sp = create_streaming_parser(spec["schema"], spec["root"])
        for i, chunk in enumerate(chunks):
            sp.push(chunk, complete=(i == len(chunks) - 1))
        stream_diffs = [
            f"streamed {d}"
            for d in _check_case(
                case_id, expected, sp.get_result(True), spec, library, action_params
            )
        ]
        batch_diffs = [
            f"batch {d}"
            for d in _check_case(
                case_id,
                expected,
                batch_parser.parse("".join(chunks)),
                spec,
                library,
                action_params,
            )
        ]
        return stream_diffs + batch_diffs

    if "patch.oui" not in files:
        return _check_case(
            case_id,
            expected,
            batch_parser.parse(files["input.oui"]),
            spec,
            library,
            action_params,
        )

    merged = merge_statements(files["input.oui"], files["patch.oui"])
    stmt_re = re.compile(r"^(\$?\w+)\s*=(?!=)")
    statements = [
        m.group(1) for line in merged.split("\n") if (m := stmt_re.match(line)) is not None
    ]
    return _check_case(
        case_id,
        expected,
        batch_parser.parse(merged),
        spec,
        library,
        action_params,
        statements=statements,
    )


def _run_validation_case(files: dict[str, str]) -> list[str]:
    cases = json.loads(files["validation.json"])["cases"]
    diffs: list[str] = []
    for idx, item in enumerate(cases):
        err = validate_field_value(item["value"], parse_structured_rules(item["rules"]))
        if (err is None) != item["valid"]:
            diffs.append(
                f"case {idx} rules={item['rules']} val={item['value']!r}: got error={err!r}"
            )
    return diffs


def _collect_handlers(session: RendererSession, root: dict[str, Any] | None) -> tuple[dict[str, Any], dict[str, Any]]:
    clicks: dict[str, Any] = {}
    inputs: dict[str, Any] = {}

    def _visit(val: Any, form_name: str | None) -> None:
        if isinstance(val, list):
            for item in val:
                _visit(item, form_name)
            return
        if not is_element_node(val):
            return
        props = val["props"]
        sid = val.get("statementId")
        tname = val["typeName"]
        if tname == "Form":
            _visit(props.get("children"), props.get("name"))
            return
        if tname == "Input":
            if sid:
                val_prop = props.get("value")
                fname = props.get("name")
                if is_binding(val_prop):
                    inputs[sid] = lambda text, vp=val_prop: session.set_binding(vp, text)
                else:
                    inputs[sid] = lambda text, fn_scope=form_name, fld=fname: session.set_field_value(
                        fn_scope, "input", fld, text
                    )
            return
        if tname == "Button":
            if sid:
                clicks[sid] = lambda lbl=props.get("label", ""), fn_scope=form_name, act=props.get("action"): session.trigger_action(
                    act, form_name=fn_scope, label=lbl
                )
            return
        for pv in props.values():
            _visit(pv, form_name)

    _visit(root, None)
    return clicks, inputs


def _run_interaction_case(program: str, interactions_doc: dict[str, Any], library: Library) -> list[str]:
    steps = interactions_doc["interactions"]
    expected = interactions_doc["expected"]

    events: list[dict[str, Any]] = []
    tool_calls: list[dict[str, Any]] = []
    tools: dict[str, Any] = {}

    def _set_tool(name: str, result_json: Any) -> None:
        def _handler(args: dict[str, Any], _n: str = name, _r: Any = result_json) -> Any:
            tool_calls.append({"tool": _n, "args": _json_norm(args)})
            return _json_norm(_r)

        tools[name] = _handler

    idx = 0
    while idx < len(steps) and "tool" in steps[idx]:
        _set_tool(steps[idx]["tool"], steps[idx]["result"])
        idx += 1

    session = RendererSession(
        library=library,
        tool_provider=tools,
        on_action=lambda ev: events.append(ev),
    )
    diffs: list[str] = []
    try:
        frame = session.update(program, is_streaming=False)
        while idx < len(steps):
            step = steps[idx]
            idx += 1
            if "tool" in step:
                _set_tool(step["tool"], step["result"])
                continue
            frame = session.evaluate()
            clicks, inputs = _collect_handlers(session, frame["root"])
            if "type" in step:
                target_id, text = step["type"]
                handler = inputs.get(target_id)
                if handler is None:
                    diffs.append(f"step {idx - 1}: nothing rendered for Input {target_id}")
                    break
                handler(text)
            else:
                target_id = step["click"]
                handler = clicks.get(target_id)
                if handler is None:
                    diffs.append(f"step {idx - 1}: nothing rendered for Button {target_id}")
                    break
                handler()

        want_events = expected.get("events") or []
        events_ok = len(want_events) == len(events) and all(
            all(_deep_equal(v, events[k].get(ek, None)) for ek, v in w.items())
            for k, w in enumerate(want_events)
        )
        if not events_ok:
            diffs.append(f"events: expected {json.dumps(want_events)}, got {json.dumps(events)}")

        for skey, sval in (expected.get("state") or {}).items():
            got = session.store.get(skey)
            if not _deep_equal(sval, got):
                diffs.append(f"state {skey}: expected {json.dumps(sval)}, got {json.dumps(got)}")

        dedup_calls = [
            c for k, c in enumerate(tool_calls) if k == 0 or not _deep_equal(c, tool_calls[k - 1])
        ]
        if "toolCalls" in expected and not _deep_equal(expected["toolCalls"], dedup_calls):
            diffs.append(
                f"toolCalls: expected {json.dumps(expected['toolCalls'])}, got {json.dumps(dedup_calls)}"
            )
    finally:
        session.dispose()
    return diffs


class TestOpenUIConformance(unittest.TestCase):
    """Dynamically populated with all 58 OpenUI 1.0 conformance fixtures."""

    spec: dict[str, Any]
    library: Library
    action_params: dict[str, list[str]]

    @classmethod
    def setUpClass(cls) -> None:
        if not FIXTURES_DIR.exists():
            raise unittest.SkipTest(f"Fixtures directory not found: {FIXTURES_DIR}")
        cls.spec, cls.library, cls.action_params = _load_fixture_library()

    def test_000_discovers_all_conformance_fixtures(self) -> None:
        areas = sorted(d for d in FIXTURES_DIR.iterdir() if d.is_dir())
        cases = [c for a in areas for c in sorted(a.iterdir()) if c.is_dir()]
        self.assertGreaterEqual(
            len(cases), 58, f"Expected at least 58 conformance fixtures, found {len(cases)}"
        )


def _register_fixture_tests() -> None:
    if not FIXTURES_DIR.exists():
        return
    for area_dir in sorted(d for d in FIXTURES_DIR.iterdir() if d.is_dir()):
        for case_dir in sorted(d for d in area_dir.iterdir() if d.is_dir()):
            case_id = f"{area_dir.name}/{case_dir.name}"
            safe_name = re.sub(r"[^A-Za-z0-9_]", "_", case_id)

            def _make_level1(cdir: Path = case_dir, cid: str = case_id) -> Any:
                def _test(self: TestOpenUIConformance) -> None:
                    files = {
                        f.name: f.read_text(encoding="utf-8")
                        for f in cdir.iterdir()
                        if f.is_file()
                    }
                    diffs = (
                        _run_validation_case(files)
                        if "validation.json" in files
                        else _run_program_case(
                            cid, files, self.spec, self.library, self.action_params
                        )
                    )
                    if diffs:
                        self.fail(f"{cid} failed:\n  " + "\n  ".join(diffs))

                return _test

            setattr(TestOpenUIConformance, f"test_level1_{safe_name}", _make_level1())

            interactions_path = case_dir / "interactions.json"
            if interactions_path.exists():

                def _make_level2(cdir: Path = case_dir, cid: str = case_id) -> Any:
                    def _test(self: TestOpenUIConformance) -> None:
                        program = (cdir / "input.oui").read_text(encoding="utf-8")
                        interactions_doc = json.loads(
                            (cdir / "interactions.json").read_text(encoding="utf-8")
                        )
                        diffs = _run_interaction_case(program, interactions_doc, self.library)
                        if diffs:
                            self.fail(f"{cid}#interactions failed:\n  " + "\n  ".join(diffs))

                    return _test

                setattr(TestOpenUIConformance, f"test_level2_{safe_name}", _make_level2())


_register_fixture_tests()


if __name__ == "__main__":
    unittest.main()
