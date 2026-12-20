"""Lexer for OpenUI Lang 1.0 (port of packages/lang-core/src/parser/lexer.ts)."""

from __future__ import annotations

import json

from .tokens import T, Token
from .types import normalize_number

_AFTER_VALUE_TOKENS = frozenset(
    {
        T.Num,
        T.Str,
        T.Ident,
        T.Type,
        T.RParen,
        T.RBrack,
        T.TrueTok,
        T.FalseTok,
        T.NullTok,
        T.StateVar,
        T.BuiltinCall,
    }
)


def _is_alpha(c: str) -> bool:
    return ("a" <= c <= "z") or ("A" <= c <= "Z") or c == "_"


def _is_alnum(c: str) -> bool:
    return ("a" <= c <= "z") or ("A" <= c <= "Z") or ("0" <= c <= "9") or c == "_"


def _unescape_double_quoted_fallback(inner: str) -> str:
    """Fallback unescaper when json.loads rejects non-JSON escapes or partial unicode escapes."""
    out: list[str] = []
    i = 0
    n = len(inner)
    while i < n:
        c = inner[i]
        if c == "\\" and i + 1 < n:
            esc = inner[i + 1]
            if esc == "n":
                out.append("\n")
                i += 2
            elif esc == "t":
                out.append("\t")
                i += 2
            elif esc == "r":
                out.append("\r")
                i += 2
            elif esc == "b":
                out.append("\b")
                i += 2
            elif esc == "f":
                out.append("\f")
                i += 2
            elif esc == '"':
                out.append('"')
                i += 2
            elif esc == "\\":
                out.append("\\")
                i += 2
            elif esc == "/":
                out.append("/")
                i += 2
            elif esc == "u" and i + 6 <= n:
                hex_part = inner[i + 2 : i + 6]
                try:
                    out.append(chr(int(hex_part, 16)))
                    i += 6
                except ValueError:
                    out.append("u")
                    i += 2
            else:
                out.append(esc)
                i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


def tokenize(src: str) -> list[Token]:
    """Tokenize an openui-lang source string into a flat token list. Lexing never fails."""
    tokens: list[Token] = []
    i = 0
    n = len(src)

    while i < n:
        while i < n and src[i] in (" ", "\t", "\r"):
            i += 1
        if i >= n:
            break

        c = src[i]

        if c == "\n":
            tokens.append(Token(T.Newline, start=i))
            i += 1
            continue

        if c == "(":
            tokens.append(Token(T.LParen))
            i += 1
            continue
        if c == ")":
            tokens.append(Token(T.RParen))
            i += 1
            continue
        if c == "[":
            tokens.append(Token(T.LBrack))
            i += 1
            continue
        if c == "]":
            tokens.append(Token(T.RBrack))
            i += 1
            continue
        if c == "{":
            tokens.append(Token(T.LBrace))
            i += 1
            continue
        if c == "}":
            tokens.append(Token(T.RBrace))
            i += 1
            continue
        if c == ",":
            tokens.append(Token(T.Comma))
            i += 1
            continue
        if c == ":":
            tokens.append(Token(T.Colon))
            i += 1
            continue

        if c == "=":
            if i + 1 < n and src[i + 1] == "=":
                tokens.append(Token(T.EqEq))
                i += 2
            else:
                tokens.append(Token(T.Equals))
                i += 1
            continue

        if c == "!":
            if i + 1 < n and src[i + 1] == "=":
                tokens.append(Token(T.NotEq))
                i += 2
            else:
                tokens.append(Token(T.Not))
                i += 1
            continue

        if c == ">":
            if i + 1 < n and src[i + 1] == "=":
                tokens.append(Token(T.GreaterEq))
                i += 2
            else:
                tokens.append(Token(T.Greater))
                i += 1
            continue

        if c == "<":
            if i + 1 < n and src[i + 1] == "=":
                tokens.append(Token(T.LessEq))
                i += 2
            else:
                tokens.append(Token(T.Less))
                i += 1
            continue

        if c == "&":
            if i + 1 < n and src[i + 1] == "&":
                i += 2
            else:
                i += 1
            tokens.append(Token(T.And))
            continue

        if c == "|":
            if i + 1 < n and src[i + 1] == "|":
                i += 2
            else:
                i += 1
            tokens.append(Token(T.Or))
            continue

        if c == ".":
            tokens.append(Token(T.Dot))
            i += 1
            continue

        if c == "?":
            tokens.append(Token(T.Question))
            i += 1
            continue

        if c == "+":
            tokens.append(Token(T.Plus))
            i += 1
            continue

        if c == "*":
            tokens.append(Token(T.Star))
            i += 1
            continue

        # Line comment: // or # to end of line
        if c == "#" or (c == "/" and i + 1 < n and src[i + 1] == "/"):
            while i < n and src[i] != "\n":
                i += 1
            continue

        if c == "/":
            tokens.append(Token(T.Slash))
            i += 1
            continue

        if c == "%":
            tokens.append(Token(T.Percent))
            i += 1
            continue

        # Double-quoted string literal
        if c == '"':
            start = i
            i += 1
            is_closed = False
            while i < n:
                if src[i] == "\\":
                    i += 2
                elif src[i] == '"':
                    i += 1
                    is_closed = True
                    break
                else:
                    i += 1
            raw_str = src[start:i]
            valid_json = raw_str if is_closed else raw_str + '"'
            try:
                tokens.append(Token(T.Str, v=json.loads(valid_json, strict=False)))
            except Exception:
                inner = raw_str[1:-1] if is_closed else raw_str[1:]
                tokens.append(Token(T.Str, v=_unescape_double_quoted_fallback(inner)))
            continue

        # Single-quoted string literal
        if c == "'":
            i += 1
            chars: list[str] = []
            while i < n:
                if src[i] == "\\":
                    i += 1
                    if i < n:
                        esc = src[i]
                        if esc == "'":
                            chars.append("'")
                        elif esc == "\\":
                            chars.append("\\")
                        elif esc == "n":
                            chars.append("\n")
                        elif esc == "t":
                            chars.append("\t")
                        else:
                            chars.append(esc)
                        i += 1
                elif src[i] == "'":
                    i += 1
                    break
                else:
                    chars.append(src[i])
                    i += 1
            tokens.append(Token(T.Str, v="".join(chars)))
            continue

        # Minus: negative number literal vs subtraction/unary operator
        if c == "-":
            prev = tokens[-1] if tokens else None
            after_value = prev is not None and prev.t in _AFTER_VALUE_TOKENS
            if not after_value and i + 1 < n and "0" <= src[i + 1] <= "9":
                pass  # Negative number literal -> fall through
            else:
                tokens.append(Token(T.Minus))
                i += 1
                continue

        # Number literal
        is_digit = "0" <= c <= "9"
        is_neg_digit = c == "-" and i + 1 < n and "0" <= src[i + 1] <= "9"
        if is_digit or is_neg_digit:
            start = i
            if src[i] == "-":
                i += 1
            while i < n and "0" <= src[i] <= "9":
                i += 1
            if i < n and src[i] == "." and i + 1 < n and "0" <= src[i + 1] <= "9":
                i += 1
                while i < n and "0" <= src[i] <= "9":
                    i += 1
            if i < n and src[i] in ("e", "E"):
                i += 1
                if i < n and src[i] in ("+", "-"):
                    i += 1
                while i < n and "0" <= src[i] <= "9":
                    i += 1
            num_slice = src[start:i]
            try:
                val: int | float = normalize_number(float(num_slice))
            except ValueError:
                val = 0
            tokens.append(Token(T.Num, v=val))
            continue

        # State variable: $identifier
        if c == "$" and i + 1 < n and _is_alpha(src[i + 1]):
            start = i
            i += 1
            while i < n and _is_alnum(src[i]):
                i += 1
            tokens.append(Token(T.StateVar, v=src[start:i], start=start))
            continue

        # Keyword or identifier
        if _is_alpha(c):
            start = i
            while i < n and _is_alnum(src[i]):
                i += 1
            word = src[start:i]
            if word == "true":
                tokens.append(Token(T.TrueTok))
                continue
            if word == "false":
                tokens.append(Token(T.FalseTok))
                continue
            if word == "null":
                tokens.append(Token(T.NullTok))
                continue
            kind = T.Type if "A" <= c <= "Z" else T.Ident
            tokens.append(Token(kind, v=word, start=start))
            continue

        # Builtin / function / action call: @identifier
        if c == "@" and i + 1 < n and _is_alpha(src[i + 1]):
            i += 1
            start = i
            while i < n and _is_alnum(src[i]):
                i += 1
            tokens.append(Token(T.BuiltinCall, v=src[start:i]))
            continue

        # Skip unknown characters
        i += 1

    tokens.append(Token(T.EOF, start=n))
    return tokens
