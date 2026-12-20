"""Built-in functions, action steps, and reserved calls for OpenUI Lang 1.0."""

from __future__ import annotations

from functools import cmp_to_key
import math
from typing import Any, Callable

from .types import (
    js_is_numeric_value,
    js_loose_equal,
    js_math_round,
    js_to_number,
    js_to_string,
    locale_sort_key,
    normalize_number,
)


def js_get_prop(obj: Any, key: str) -> Any:
    """JS-compatible property read on dicts and lists (e.g. `arr['0']`, `arr['length']`)."""
    if obj is None:
        return None
    if isinstance(obj, dict):
        if key.startswith("__openui_") or key == "type" and obj.get("type") == "element":
            # Component instances act like opaque objects in expressions: member access gives null.
            if obj.get("type") == "element":
                return None
        if obj.get("type") == "element":
            return None
        return obj.get(key, None)
    if isinstance(obj, list):
        if key == "length":
            return len(obj)
        if key.isdigit():
            idx = int(key)
            return obj[idx] if 0 <= idx < len(obj) else None
        return None
    return None


def resolve_field(obj: Any, path: str) -> Any:
    """Resolve a possibly dot-separated field path on an object/list."""
    if not path or obj is None:
        return None
    if "." not in path:
        return js_get_prop(obj, path)
    cur = obj
    for part in path.split("."):
        if cur is None:
            return None
        cur = js_get_prop(cur, part)
    return cur


def _sum_of(arr: list[Any]) -> int | float:
    total: int | float = 0
    for item in arr:
        total += js_to_number(item)
    return normalize_number(total)


def _elementwise(value: Any, fn: Callable[[int | float], int | float]) -> Any:
    if isinstance(value, list):
        return [_elementwise(item, fn) for item in value]
    return normalize_number(fn(js_to_number(value)))


def _fn_count(args: dict[str, Any]) -> int:
    arr = args.get("array")
    return len(arr) if isinstance(arr, list) else 0


def _fn_first(args: dict[str, Any]) -> Any:
    arr = args.get("array")
    if isinstance(arr, list) and arr:
        return arr[0] if arr[0] is not None else None
    return None


def _fn_last(args: dict[str, Any]) -> Any:
    arr = args.get("array")
    if isinstance(arr, list) and arr:
        return arr[-1] if arr[-1] is not None else None
    return None


def _fn_sum(args: dict[str, Any]) -> int | float:
    nums = args.get("numbers")
    return _sum_of(nums) if isinstance(nums, list) else 0


def _fn_avg(args: dict[str, Any]) -> int | float:
    nums = args.get("numbers")
    if isinstance(nums, list) and nums:
        return normalize_number(_sum_of(nums) / len(nums))
    return 0


def _fn_min(args: dict[str, Any]) -> int | float:
    nums = args.get("numbers")
    if isinstance(nums, list) and nums:
        vals = [js_to_number(x) for x in nums]
        return normalize_number(min(vals))
    return 0


def _fn_max(args: dict[str, Any]) -> int | float:
    nums = args.get("numbers")
    if isinstance(nums, list) and nums:
        vals = [js_to_number(x) for x in nums]
        return normalize_number(max(vals))
    return 0


def _fn_sort(args: dict[str, Any]) -> Any:
    arr = args.get("array")
    if not isinstance(arr, list):
        return arr
    raw_field = args.get("field")
    field = "" if raw_field is None else js_to_string(raw_field)
    raw_dir = args.get("direction")
    desc = ("asc" if raw_dir is None else js_to_string(raw_dir)) == "desc"

    def compare(a: Any, b: Any) -> int:
        av = resolve_field(a, field) if field else a
        bv = resolve_field(b, field) if field else b
        if js_is_numeric_value(av) and js_is_numeric_value(bv):
            diff = js_to_number(av) - js_to_number(bv)
            res = -1 if diff < 0 else (1 if diff > 0 else 0)
            return -res if desc else res
        ka = locale_sort_key("" if av is None else js_to_string(av))
        kb = locale_sort_key("" if bv is None else js_to_string(bv))
        res = -1 if ka < kb else (1 if ka > kb else 0)
        return -res if desc else res

    return sorted(arr, key=cmp_to_key(compare))


def _fn_filter(args: dict[str, Any]) -> list[Any]:
    arr = args.get("array")
    if not isinstance(arr, list):
        return []
    raw_field = args.get("field")
    field = "" if raw_field is None else js_to_string(raw_field)
    raw_op = args.get("operator")
    op = "==" if raw_op is None else js_to_string(raw_op)
    target = args.get("value")

    out: list[Any] = []
    for item in arr:
        v = resolve_field(item, field) if field else item
        matched = False
        if op == "==":
            matched = js_loose_equal(v, target)
        elif op == "!=":
            matched = not js_loose_equal(v, target)
        elif op == ">":
            matched = js_to_number(v) > js_to_number(target)
        elif op == "<":
            matched = js_to_number(v) < js_to_number(target)
        elif op == ">=":
            matched = js_to_number(v) >= js_to_number(target)
        elif op == "<=":
            matched = js_to_number(v) <= js_to_number(target)
        elif op == "contains":
            vs = "" if v is None else js_to_string(v)
            ts = "" if target is None else js_to_string(target)
            matched = ts in vs
        if matched:
            out.append(item)
    return out


def _fn_round(args: dict[str, Any]) -> Any:
    number = args.get("number")
    decimals = args.get("decimals")
    d = js_to_number(decimals) if decimals is not None else 0
    factor = math.pow(10, d)
    if factor == 0 or not math.isfinite(factor):
        return _elementwise(number, lambda _: 0)
    return _elementwise(number, lambda n: js_math_round(n * factor) / factor)


def _fn_abs(args: dict[str, Any]) -> Any:
    return _elementwise(args.get("number"), abs)


def _fn_floor(args: dict[str, Any]) -> Any:
    return _elementwise(args.get("number"), math.floor)


def _fn_ceil(args: dict[str, Any]) -> Any:
    return _elementwise(args.get("number"), math.ceil)


# Ordered list matching packages/lang-core/src/parser/builtins.ts for byte-identical prompts.
BUILTIN_FUNCTIONS_LIST: list[dict[str, Any]] = [
    {
        "name": "Count",
        "signature": "Count(array: any[]) → number",
        "description": "Returns array length",
        "params": ["array"],
        "fn": _fn_count,
    },
    {
        "name": "First",
        "signature": "First(array: any[]) → any",
        "description": "Returns first element of array",
        "params": ["array"],
        "fn": _fn_first,
    },
    {
        "name": "Last",
        "signature": "Last(array: any[]) → any",
        "description": "Returns last element of array",
        "params": ["array"],
        "fn": _fn_last,
    },
    {
        "name": "Sum",
        "signature": "Sum(numbers: number[]) → number",
        "description": "Sum of numeric array",
        "params": ["numbers"],
        "fn": _fn_sum,
    },
    {
        "name": "Avg",
        "signature": "Avg(numbers: number[]) → number",
        "description": "Average of numeric array",
        "params": ["numbers"],
        "fn": _fn_avg,
    },
    {
        "name": "Min",
        "signature": "Min(numbers: number[]) → number",
        "description": "Minimum value in array",
        "params": ["numbers"],
        "fn": _fn_min,
    },
    {
        "name": "Max",
        "signature": "Max(numbers: number[]) → number",
        "description": "Maximum value in array",
        "params": ["numbers"],
        "fn": _fn_max,
    },
    {
        "name": "Sort",
        "signature": 'Sort(array: any[], field: string, direction?: "asc" | "desc") → any[]',
        "description": 'Sort array by field. Direction: "asc" (default) or "desc"',
        "params": ["array", "field", "direction"],
        "fn": _fn_sort,
    },
    {
        "name": "Filter",
        "signature": 'Filter(array: any[], field: string, operator: "==" | "!=" | ">" | "<" | ">=" | "<=" | "contains", value: any) → any[]',
        "description": "Filter array by field value",
        "params": ["array", "field", "operator", "value"],
        "fn": _fn_filter,
    },
    {
        "name": "Round",
        "signature": "Round(number: number | number[], decimals?: number) → number | number[]",
        "description": "Round to N decimal places (default 0)",
        "params": ["number", "decimals"],
        "fn": _fn_round,
    },
    {
        "name": "Abs",
        "signature": "Abs(number: number | number[]) → number | number[]",
        "description": "Absolute value",
        "params": ["number"],
        "fn": _fn_abs,
    },
    {
        "name": "Floor",
        "signature": "Floor(number: number | number[]) → number | number[]",
        "description": "Round down to nearest integer",
        "params": ["number"],
        "fn": _fn_floor,
    },
    {
        "name": "Ceil",
        "signature": "Ceil(number: number | number[]) → number | number[]",
        "description": "Round up to nearest integer",
        "params": ["number"],
        "fn": _fn_ceil,
    },
    {
        "name": "Each",
        "signature": "Each(array: any[], varName: string, template: any)",
        "description": (
            "Evaluate template for each element. varName is the loop variable — use it ONLY inside "
            "the template expression (inline). Do NOT create a separate statement for the template."
        ),
        "params": ["array", "varName", "template"],
        "lazy": True,
    },
]

BUILTINS: dict[str, dict[str, Any]] = {b["name"]: b for b in BUILTIN_FUNCTIONS_LIST}

ACTION_STEPS = {
    "Run": "run",
    "ToAssistant": "continue_conversation",
    "OpenUrl": "open_url",
    "Set": "set",
    "Reset": "reset",
}

BUILTIN_STEPS_LIST: list[dict[str, Any]] = [
    {
        "name": "Run",
        "signature": "Run(ref: Query | Mutation)",
        "description": "Execute a Mutation or re-fetch a Query (ref must be a declared Query/Mutation)",
        "params": ["ref"],
        "lazy": True,
    },
    {
        "name": "ToAssistant",
        "signature": "ToAssistant(message: string, context?: any)",
        "description": (
            'Send a message to the assistant (for conversational buttons like "Tell me more", '
            '"Explain this"). The optional context is any value (object, array, string, number) '
            'passed to the assistant as hidden data, e.g. @ToAssistant("Show details", {orderId: 42})'
        ),
        "params": ["message", "context"],
        "step": lambda a: {
            "type": ACTION_STEPS["ToAssistant"],
            "message": "" if a.get("message") is None else js_to_string(a.get("message")),
            **({"context": a["context"]} if a.get("context") is not None else {}),
        },
    },
    {
        "name": "OpenUrl",
        "signature": "OpenUrl(url: string)",
        "description": "Navigate to a URL",
        "params": ["url"],
        "step": lambda a: {
            "type": ACTION_STEPS["OpenUrl"],
            "url": "" if a.get("url") is None else js_to_string(a.get("url")),
        },
    },
    {
        "name": "Set",
        "signature": "Set(variable: $variable, value: any)",
        "description": "Set a $variable to a specific value",
        "params": ["variable", "value"],
        "lazy": True,
    },
    {
        "name": "Reset",
        "signature": "Reset(variable: $variable)",
        "description": (
            "Reset $variables to their declared defaults; pass several to reset each "
            '(e.g. @Reset($title, $priority) restores $title="" and $priority="medium")'
        ),
        "params": ["variable"],
        "lazy": True,
    },
]

BUILTIN_STEPS: dict[str, dict[str, Any]] = {s["name"]: s for s in BUILTIN_STEPS_LIST}

ACTION_DEFS: dict[str, dict[str, Any]] = {
    "ActionExpression": {
        "anyOf": [
            {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "const": "open_url"},
                    "url": {"type": "string"},
                },
                "required": ["type", "url"],
            },
            {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "const": "continue_conversation"},
                    "context": {"type": "string"},
                },
                "required": ["type"],
            },
            {
                "type": "object",
                "properties": {
                    "type": {"type": "string"},
                    "params": {"type": "object"},
                },
                "required": ["type"],
            },
        ]
    },
    "OpenUrl": {
        "type": "object",
        "properties": {
            "type": {"type": "string", "const": "open_url"},
            "url": {"type": "string"},
        },
        "required": ["type", "url"],
    },
    "ToAssistant": {
        "type": "object",
        "properties": {
            "type": {"type": "string", "const": "continue_conversation"},
            "context": {"type": "string"},
        },
        "required": ["type"],
    },
}

BUILTIN_CALLS: dict[str, dict[str, Any]] = {}
for _b in BUILTIN_FUNCTIONS_LIST:
    BUILTIN_CALLS[_b["name"]] = {
        "kind": "function",
        "params": [{"name": p, "required": False, "defaultValue": None} for p in _b["params"]],
        "builtin": True,
        **({"lazy": True} if _b.get("lazy") else {}),
    }
for _s in BUILTIN_STEPS_LIST:
    BUILTIN_CALLS[_s["name"]] = {
        "kind": "action",
        "params": [{"name": p, "required": False, "defaultValue": None} for p in _s["params"]],
        "builtin": True,
        **({"lazy": True} if _s.get("lazy") else {}),
    }
BUILTIN_CALLS["Action"] = {
    "kind": "action",
    "params": [{"name": "steps", "required": True}],
    "builtin": True,
    "lazy": True,
}

RESERVED_CALLS = {"Query": "Query", "Mutation": "Mutation"}


def get_call_defs(cat: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if cat is not None and "_call_defs" in cat:
        return cat["_call_defs"]
    return BUILTIN_CALLS


def is_builtin(name: str) -> bool:
    return name in BUILTIN_CALLS


def is_step(name: str, actions: dict[str, Any] | None = None) -> bool:
    c = BUILTIN_CALLS.get(name)
    if c is not None and c.get("kind") == "action":
        return True
    return bool(actions and name in actions)


def is_reserved_call(name: str) -> bool:
    return name in RESERVED_CALLS
