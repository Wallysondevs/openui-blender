"""Core types, sentinels, AST utilities, and ECMA-262 coercion helpers for OpenUI Lang 1.0."""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any, Callable
import unicodedata

# Unique sentinels distinguishing JS `undefined` and validation failure from Python `None` (JS `null`).
UNSET: Any = object()
INVALID: Any = object()


class CustomStepDict(dict):
    """Marker dict subclass for custom action steps created by real @Action calls."""


@dataclass
class PropDef:
    """Declarative property / parameter definition for components, functions, and actions."""

    name: str
    type: str | list[str] = "any"
    required: bool = False
    default: Any = None
    enum: list[str] | None = None
    items_ref: str | list[str] | None = None
    bindable: bool = False
    description: str = ""
    schema: dict[str, Any] | None = None


# ─── Public node / value type guards ─────────────────────────────────────────


def is_element_node(val: Any) -> bool:
    """Return True if `val` is a materialized or evaluated OpenUI ElementNode dict."""
    return (
        isinstance(val, dict)
        and val.get("type") == "element"
        and isinstance(val.get("typeName"), str)
        and isinstance(val.get("props"), dict)
    )


def is_binding(val: Any) -> bool:
    """Return True if `val` is a reactive two-way `$binding` descriptor."""
    return isinstance(val, dict) and "$binding" in val


def is_action_plan(val: Any) -> bool:
    """Return True if `val` is an evaluated ActionPlan (`{'steps': [...]}`)."""
    return isinstance(val, dict) and isinstance(val.get("steps"), list)


# ─── AST helpers ─────────────────────────────────────────────────────────────

AST_KINDS = frozenset(
    {
        "Comp",
        "Ref",
        "StateRef",
        "RuntimeRef",
        "BinOp",
        "UnaryOp",
        "Ternary",
        "Member",
        "Index",
        "Assign",
        "Str",
        "Num",
        "Bool",
        "Null",
        "Arr",
        "Obj",
        "Ph",
    }
)

RUNTIME_EXPR_KINDS = frozenset(
    {
        "StateRef",
        "RuntimeRef",
        "BinOp",
        "UnaryOp",
        "Ternary",
        "Member",
        "Index",
        "Assign",
    }
)


def is_ast_node(val: Any) -> bool:
    """Check if `val` is an AST node dict."""
    return isinstance(val, dict) and val.get("k") in AST_KINDS


def is_runtime_expr(node: dict[str, Any]) -> bool:
    """Check if an AST node survives parser lowering for runtime evaluation."""
    return node.get("k") in RUNTIME_EXPR_KINDS


def walk_ast(node: dict[str, Any], visit: Callable[[dict[str, Any]], None]) -> None:
    """Depth-first walk over an AST node tree."""

    def _walk(cur: Any) -> None:
        if not is_ast_node(cur):
            return
        visit(cur)
        k = cur["k"]
        if k == "Comp":
            for a in cur.get("args", ()):
                _walk(a)
            for v in (cur.get("mappedProps") or {}).values():
                _walk(v)
        elif k == "Arr":
            for el in cur.get("els", ()):
                _walk(el)
        elif k == "Obj":
            for _, v in cur.get("entries", ()):
                _walk(v)
        elif k == "BinOp":
            _walk(cur["left"])
            _walk(cur["right"])
        elif k == "UnaryOp":
            _walk(cur["operand"])
        elif k == "Ternary":
            _walk(cur["cond"])
            _walk(cur["then"])
            _walk(cur["else"])
        elif k == "Member":
            _walk(cur["obj"])
        elif k == "Index":
            _walk(cur["obj"])
            _walk(cur["index"])
        elif k == "Assign":
            _walk(cur["value"])

    _walk(node)


def to_literal_ast(value: Any) -> dict[str, Any]:
    """Convert a plain runtime value into a literal AST node."""
    if value is None or value is UNSET:
        return {"k": "Null"}
    if isinstance(value, bool):
        return {"k": "Bool", "v": value}
    if isinstance(value, (int, float)):
        return {"k": "Num", "v": normalize_number(value)}
    if isinstance(value, str):
        return {"k": "Str", "v": value}
    if isinstance(value, list):
        return {"k": "Arr", "els": [to_literal_ast(x) for x in value]}
    if isinstance(value, dict):
        return {"k": "Obj", "entries": [(str(k), to_literal_ast(v)) for k, v in value.items()]}
    return {"k": "Null"}


def literal_value(node: dict[str, Any]) -> tuple[bool, Any]:
    """Extract `(True, value)` if `node` is a pure literal AST, else `(False, None)`."""
    k = node.get("k")
    if k in ("Str", "Num", "Bool"):
        return True, node["v"]
    if k == "Null":
        return True, None
    if k == "Arr":
        out: list[Any] = []
        for el in node.get("els", ()):
            ok, val = literal_value(el)
            if not ok:
                return False, None
            out.append(val)
        return True, out
    if k == "Obj":
        obj: dict[str, Any] = {}
        for key, el in node.get("entries", ()):
            ok, val = literal_value(el)
            if not ok:
                return False, None
            obj[key] = val
        return True, obj
    return False, None


# ─── ECMA-262 coercion, equality, formatting & collation ─────────────────────

_HEX_RE = re.compile(r"^0[xX][0-9a-fA-F]+$")
_BIN_RE = re.compile(r"^0[bB][01]+$")
_OCT_RE = re.compile(r"^0[oO][0-7]+$")
_NUM_STR_RE = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$")


def normalize_number(n: int | float) -> int | float:
    """Normalize JS-like numbers so whole floats become `int` and `-0.0` becomes `0`."""
    if isinstance(n, bool):
        return 1 if n else 0
    if isinstance(n, int):
        return n
    if not math.isfinite(n):
        return 0
    if n == 0.0:
        return 0
    if n.is_integer():
        return int(n)
    return n


def js_parse_number_strict(s: str) -> tuple[bool, int | float]:
    """ECMA-262 StringToNumber: returns `(True, num)` if valid finite JS Number(s), else `(False, 0)`."""
    stripped = s.strip()
    if stripped == "":
        return True, 0
    if _HEX_RE.match(stripped):
        return True, int(stripped, 16)
    if _BIN_RE.match(stripped):
        return True, int(stripped, 2)
    if _OCT_RE.match(stripped):
        return True, int(stripped, 8)
    if _NUM_STR_RE.match(stripped):
        try:
            f = float(stripped)
            if math.isfinite(f):
                return True, normalize_number(f)
        except ValueError:
            pass
    return False, 0


def js_to_number(val: Any) -> int | float:
    """OpenUI `toNumber` (spec 3.1): numbers stay numbers, strings parse or 0, true->1, else 0."""
    if isinstance(val, bool):
        return 1 if val else 0
    if isinstance(val, (int, float)):
        return normalize_number(val)
    if isinstance(val, str):
        ok, n = js_parse_number_strict(val)
        return n if ok else 0
    return 0


def js_is_numeric_value(val: Any) -> bool:
    """Used by `@Sort`: true when `val` is a number or a non-empty string that parses as a number."""
    if isinstance(val, bool):
        return False
    if isinstance(val, (int, float)):
        return math.isfinite(val)
    if isinstance(val, str) and val != "":
        ok, _ = js_parse_number_strict(val)
        return ok
    return False


def js_truthy(val: Any) -> bool:
    """ECMA-262 ToBoolean: emptylists and empty objects/elements are truthy in JS!"""
    if val is None or val is UNSET:
        return False
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return val != 0 and not math.isnan(val)
    if isinstance(val, str):
        return len(val) > 0
    # Arrays, objects, ElementNodes, ActionPlans are all objects in JS -> truthy!
    return True


def js_to_string(val: Any) -> str:
    """ECMA-262 ToString for OpenUI values (with null/undefined mapped to "" where appropriate)."""
    if val is None or val is UNSET:
        return ""
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        if not math.isfinite(val):
            return "0"
        if val == 0.0:
            return "0"
        if val.is_integer():
            return str(int(val))
        return repr(val)
    if isinstance(val, str):
        return val
    if isinstance(val, list):
        return ",".join(js_to_string(x) for x in val)
    return "[object Object]"


def _js_to_primitive_for_eq(val: Any) -> Any:
    """Convert JS object/array to primitive for `==` comparison."""
    if isinstance(val, list):
        return js_to_string(val)
    if isinstance(val, dict):
        return "[object Object]"
    return val


def js_loose_equal(a: Any, b: Any) -> bool:
    """ECMA-262 IsLooselyEqual (`==`)."""
    a_null = a is None or a is UNSET
    b_null = b is None or b is UNSET
    if a_null and b_null:
        return True
    if a_null or b_null:
        return False

    # Same JS type checks (remember bool is a subclass of int in Python!)
    a_is_bool = isinstance(a, bool)
    b_is_bool = isinstance(b, bool)
    if a_is_bool and b_is_bool:
        return a is b

    a_is_num = not a_is_bool and isinstance(a, (int, float))
    b_is_num = not b_is_bool and isinstance(b, (int, float))
    if a_is_num and b_is_num:
        if math.isnan(a) or math.isnan(b):
            return False
        return float(a) == float(b)

    if isinstance(a, str) and isinstance(b, str):
        return a == b

    if isinstance(a, (list, dict)) and isinstance(b, (list, dict)):
        return a is b

    # Coerce bool to number per ECMA-262 step 8/9
    if a_is_bool:
        return js_loose_equal(1 if a else 0, b)
    if b_is_bool:
        return js_loose_equal(a, 1 if b else 0)

    # String vs Number per ECMA-262 step 4/5: compare as numbers; invalid numeric string -> NaN -> False
    if a_is_num and isinstance(b, str):
        ok, bn = js_parse_number_strict(b)
        return ok and float(a) == float(bn)
    if isinstance(a, str) and b_is_num:
        ok, an = js_parse_number_strict(a)
        return ok and float(an) == float(b)

    # Object/Array vs String/Number
    if isinstance(a, (list, dict)):
        return js_loose_equal(_js_to_primitive_for_eq(a), b)
    if isinstance(b, (list, dict)):
        return js_loose_equal(a, _js_to_primitive_for_eq(b))

    return a == b


def js_math_round(n: float) -> int:
    """ECMA-262 Math.round: half rounds toward +Infinity (`2.5 -> 3`, `-2.5 -> -2`)."""
    if not math.isfinite(n):
        return 0
    return math.floor(n + 0.5)


def locale_sort_key(s: str) -> tuple[str, str, tuple[int, ...]]:
    """Deterministic UCA-style collation key matching JS `String.prototype.localeCompare()`.

    1. Primary weight: base letters ignoring diacritics and case (`é` -> `e`, `B` -> `b`)
    2. Secondary weight: NFD casefolded string (unaccented `e` before accented `é`)
    3. Tertiary weight: lowercase (0) sorts before uppercase (1) (`"b"` before `"B"`)
    """
    decomp = unicodedata.normalize("NFKD", s)
    base_chars = [ch for ch in decomp if not unicodedata.combining(ch)]
    primary = "".join(base_chars).casefold()
    secondary = decomp.casefold()
    tertiary = tuple(1 if ch.isupper() else 0 for ch in s)
    return (primary, secondary, tertiary)
