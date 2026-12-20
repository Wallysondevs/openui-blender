"""Pratt precedence expression parser for OpenUI Lang 1.0."""

from __future__ import annotations

from typing import Any

from .builtins import is_builtin
from .tokens import T, Token

PREC_TERNARY = 1
PREC_OR = 2
PREC_AND = 3
PREC_EQ = 4
PREC_CMP = 5
PREC_ADD = 6
PREC_MUL = 7
PREC_UNARY = 8
PREC_MEMBER = 9

_EOF_TOKEN = Token(T.EOF)

_INFIX_PREC: dict[T, int] = {
    T.Question: PREC_TERNARY,
    T.Or: PREC_OR,
    T.And: PREC_AND,
    T.EqEq: PREC_EQ,
    T.NotEq: PREC_EQ,
    T.Greater: PREC_CMP,
    T.Less: PREC_CMP,
    T.GreaterEq: PREC_CMP,
    T.LessEq: PREC_CMP,
    T.Plus: PREC_ADD,
    T.Minus: PREC_ADD,
    T.Star: PREC_MUL,
    T.Slash: PREC_MUL,
    T.Percent: PREC_MUL,
    T.Dot: PREC_MEMBER,
    T.LBrack: PREC_MEMBER,
}

_BINARY_OPS: dict[T, tuple[str, int]] = {
    T.Plus: ("+", PREC_ADD),
    T.Minus: ("-", PREC_ADD),
    T.Star: ("*", PREC_MUL),
    T.Slash: ("/", PREC_MUL),
    T.Percent: ("%", PREC_MUL),
    T.EqEq: ("==", PREC_EQ),
    T.NotEq: ("!=", PREC_EQ),
    T.Greater: (">", PREC_CMP),
    T.Less: ("<", PREC_CMP),
    T.GreaterEq: (">=", PREC_CMP),
    T.LessEq: ("<=", PREC_CMP),
    T.And: ("&&", PREC_AND),
    T.Or: ("||", PREC_OR),
}


def parse_expression(tokens: list[Token]) -> dict[str, Any]:
    """Parse an expression token list into an AST dict."""
    pos = 0
    n = len(tokens)

    def cur() -> Token:
        return tokens[pos] if pos < n else _EOF_TOKEN

    def adv() -> Token:
        nonlocal pos
        tok = tokens[pos] if pos < n else _EOF_TOKEN
        pos += 1
        return tok

    def eat(kind: T) -> None:
        nonlocal pos
        if pos < n and tokens[pos].t == kind:
            pos += 1

    def parse_expr(min_prec: int = 0) -> dict[str, Any]:
        left = parse_prefix()
        while _INFIX_PREC.get(cur().t, 0) > min_prec:
            left = parse_infix(left)
        return left

    def parse_prefix() -> dict[str, Any]:
        tok = cur()
        tt = tok.t

        if tt == T.Str:
            adv()
            return {"k": "Str", "v": str(tok.v)}
        if tt == T.Num:
            adv()
            return {"k": "Num", "v": tok.v}
        if tt == T.TrueTok:
            adv()
            return {"k": "Bool", "v": True}
        if tt == T.FalseTok:
            adv()
            return {"k": "Bool", "v": False}
        if tt == T.NullTok:
            adv()
            return {"k": "Null"}
        if tt == T.LBrack:
            return parse_arr()
        if tt == T.LBrace:
            return parse_obj()

        if tt == T.StateVar:
            name = str(tok.v)
            adv()
            if cur().t == T.Equals:
                adv()
                return {"k": "Assign", "target": name, "value": parse_expr(0)}
            return {"k": "StateRef", "n": name}

        if tt == T.Type:
            name = str(tok.v)
            next_tok = tokens[pos + 1] if pos + 1 < n else _EOF_TOKEN
            if next_tok.t == T.LParen and (not is_builtin(name) or name == "Action"):
                return parse_comp()
            adv()
            return {"k": "Ref", "n": name}

        if tt == T.BuiltinCall:
            next_tok = tokens[pos + 1] if pos + 1 < n else _EOF_TOKEN
            if next_tok.t == T.LParen:
                call = parse_comp()
                if call["k"] == "Comp" and not is_builtin(call["name"]):
                    call["fn"] = True
                return call
            adv()
            return {"k": "Ref", "n": str(tok.v)}

        if tt == T.Ident:
            adv()
            return {"k": "Ref", "n": str(tok.v)}

        if tt == T.Not:
            adv()
            return {"k": "UnaryOp", "op": "!", "operand": parse_expr(PREC_UNARY)}

        if tt == T.Minus:
            adv()
            return {"k": "UnaryOp", "op": "-", "operand": parse_expr(PREC_UNARY)}

        if tt == T.LParen:
            adv()
            inner = parse_expr(0)
            eat(T.RParen)
            return inner

        adv()
        return {"k": "Null"}

    def parse_infix(left: dict[str, Any]) -> dict[str, Any]:
        tok = cur()
        tt = tok.t

        if tt in _BINARY_OPS:
            op_str, prec = _BINARY_OPS[tt]
            adv()
            return {"k": "BinOp", "op": op_str, "left": left, "right": parse_expr(prec)}

        if tt == T.Question:
            adv()
            then_branch = parse_expr(0)
            eat(T.Colon)
            else_branch = parse_expr(0)
            return {"k": "Ternary", "cond": left, "then": then_branch, "else": else_branch}

        if tt == T.Dot:
            adv()
            ft = cur()
            if ft.t in (T.Ident, T.Type, T.Str, T.Num):
                adv()
                field = str(ft.v)
            elif ft.t == T.StateVar:
                adv()
                field = str(ft.v).lstrip("$")
            else:
                adv()
                field = "?"
            return {"k": "Member", "obj": left, "field": field}

        if tt == T.LBrack:
            adv()
            index = parse_expr(0)
            eat(T.RBrack)
            return {"k": "Index", "obj": left, "index": index}

        return left

    def parse_comp() -> dict[str, Any]:
        name = str(cur().v)
        adv()
        eat(T.LParen)
        args: list[dict[str, Any]] = []
        while cur().t not in (T.RParen, T.EOF):
            args.append(parse_expr(0))
            if cur().t == T.Comma:
                adv()
        eat(T.RParen)
        return {"k": "Comp", "name": name, "args": args}

    def parse_arr() -> dict[str, Any]:
        adv()
        els: list[dict[str, Any]] = []
        while cur().t not in (T.RBrack, T.EOF):
            els.append(parse_expr(0))
            if cur().t == T.Comma:
                adv()
        eat(T.RBrack)
        return {"k": "Arr", "els": els}

    def parse_obj() -> dict[str, Any]:
        adv()
        entries: list[tuple[str, dict[str, Any]]] = []
        while cur().t not in (T.RBrace, T.EOF):
            kt = cur()
            if kt.t in (T.Ident, T.Str, T.Type, T.Num):
                adv()
                key = str(kt.v)
            elif kt.t == T.StateVar:
                adv()
                key = str(kt.v).lstrip("$")
            else:
                adv()
                key = "?"
            eat(T.Colon)
            entries.append((key, parse_expr(0)))
            if cur().t == T.Comma:
                adv()
        eat(T.RBrace)
        return {"k": "Obj", "entries": entries}

    return parse_expr(0)
