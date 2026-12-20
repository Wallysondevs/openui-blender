"""Incremental statement merge & reachability GC for OpenUI Lang 1.0 (spec section 7)."""

from __future__ import annotations

from typing import Any

from .expressions import parse_expression
from .lexer import tokenize
from .parser import strip_fences
from .statements import split
from .types import walk_ast


def _parse_statements(text: str) -> list[dict[str, Any]]:
    cleaned = strip_fences(text)
    out: list[dict[str, Any]] = []
    for stmt in split(tokenize(cleaned)):
        start = stmt.start if stmt.start is not None else 0
        end = stmt.end if stmt.end is not None else len(cleaned)
        out.append(
            {
                "id": stmt.id,
                "ast": parse_expression(stmt.tokens),
                "raw": cleaned[start:end].rstrip(),
            }
        )
    return out


def _collect_refs(node: dict[str, Any], out: set[str]) -> None:
    def _visit(cur: dict[str, Any]) -> None:
        k = cur.get("k")
        if k in ("Ref", "RuntimeRef"):
            out.add(cur["n"])

    walk_ast(node, _visit)


def _gc_unreachable(
    order: list[str],
    merged: dict[str, str],
    asts: dict[str, dict[str, Any]],
    root_id: str = "root",
) -> None:
    if root_id not in asts:
        return

    reachable: set[str] = {root_id}
    queue: list[str] = [root_id]

    while queue:
        sid = queue.pop()
        ast = asts.get(sid)
        if not ast:
            continue
        refs: set[str] = set()
        _collect_refs(ast, refs)
        for ref in refs:
            if ref not in reachable and ref in asts:
                reachable.add(ref)
                queue.append(ref)

    for sid in order:
        if sid.startswith("$"):
            reachable.add(sid)

    for i in range(len(order) - 1, -1, -1):
        sid = order[i]
        if sid not in reachable:
            merged.pop(sid, None)
            order.pop(i)


def merge_statements(
    existing: str,
    patch: str,
    root_id: str = "root",
    gc: bool = True,
) -> str:
    """Merge an existing OpenUI Lang program with a statement patch (spec section 7)."""
    existing_stmts = _parse_statements(existing)
    patch_stmts = _parse_statements(patch)

    if not existing_stmts:
        return "\n".join(s["raw"] for s in patch_stmts)
    if not patch_stmts:
        return existing

    merged: dict[str, str] = {}
    asts: dict[str, dict[str, Any]] = {}
    order: list[str] = []

    for stmt in existing_stmts:
        sid = stmt["id"]
        if sid not in merged:
            order.append(sid)
        merged[sid] = stmt["raw"]
        asts[sid] = stmt["ast"]

    for stmt in patch_stmts:
        sid = stmt["id"]
        if stmt["ast"].get("k") == "Null":
            merged.pop(sid, None)
            asts.pop(sid, None)
            if sid in order:
                order.remove(sid)
            continue
        if sid not in merged:
            order.append(sid)
        merged[sid] = stmt["raw"]
        asts[sid] = stmt["ast"]

    if gc:
        _gc_unreachable(order, merged, asts, root_id)

    return "\n".join(merged[sid] for sid in order if sid in merged)
