"""OpenUI message protocol & response bundle parser (spec section 7 of prompt.md)."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote, unquote_plus

PREFIX = "]]>openui:"
_MARKER_RE = re.compile(r"^\]\]>openui:([a-z]+)(?:\?(.*))?$")
_RETRY_RE = re.compile(r"([^\n])(?=\]\]>openui:content(?:\?|\r?\n|$))")
_RETRY_CUT_RE = re.compile(r"[^\n](\]\]>[a-z:]*)$")

_SCRIPTS_MARKER = "]]>openui:scripts"
_CONTENT_LINE_RE = re.compile(r"^\]\]>openui:content(?:\?.*)?\r?$(\n?)", re.MULTILINE)
_BARE_SCRIPTS_RE = re.compile(r"^\]\]>openui:scripts(?=\?|\r?$)", re.MULTILINE)


def _encode_attr(s: str) -> str:
    """Match URLSearchParams encoding (`%20` -> `+`, encode `!`, `'`, `(`, `)`, `~`)."""
    encoded = quote(str(s), safe="-._*")
    return encoded.replace("%20", "+") if "%20" in encoded else quote(str(s), safe="-._* ").replace(" ", "+")


def _decode_attr(s: str) -> str:
    try:
        return unquote_plus(s)
    except Exception:
        return s


def _read_attributes(query: str | None = None) -> dict[str, str]:
    if not query:
        return {}
    out: dict[str, str] = {}
    for pair in query.split("&"):
        eq = pair.find("=")
        key = _decode_attr(pair if eq == -1 else pair[:eq])
        if key:
            out[key] = "" if eq == -1 else _decode_attr(pair[eq + 1 :])
    return out


def parse_message(raw: str, streaming: bool = False) -> dict[str, Any]:
    """Split a stored OpenUI message into `content`, `context`, `attributes`, and `end`."""
    if "]]>" not in raw:
        nl = raw.rfind("\n")
        last = raw[nl + 1 :]
        held = streaming and last != "" and PREFIX.startswith(last)
        if held:
            cut = raw[: max(nl, 0)]
            if cut.endswith("\r"):
                cut = cut[:-1]
            content = cut
        else:
            content = raw
        return {"content": content, "context": None, "attributes": {}, "end": False}

    text = _RETRY_RE.sub(r"\1\n", raw)
    cut_match = _RETRY_CUT_RE.search(text) if streaming else None
    if cut_match and f"{PREFIX}content".startswith(cut_match.group(1)):
        text = text[: cut_match.start() + 1]

    lines = text.split("\n")
    last = lines[-1] if lines else ""
    held = streaming and last != "" and (last.startswith(PREFIX) or PREFIX.startswith(last))
    if held:
        lines.pop()

    sections: list[dict[str, Any]] = [{"kind": None, "attributes": {}, "lines": []}]

    def _close_section() -> None:
        body: list[str] = sections[-1]["lines"]
        if body and body[-1].endswith("\r"):
            body[-1] = body[-1][:-1]

    end_at = -1
    for i, line in enumerate(lines):
        stripped_cr = line[:-1] if line.endswith("\r") else line
        m = _MARKER_RE.match(stripped_cr)
        if not m:
            sections[-1]["lines"].append(line)
            continue
        _close_section()
        kind = m.group(1)
        if kind == "end":
            end_at = len(sections) - 1
            if i == len(lines) - 2 and lines[i + 1] == "":
                break
            continue
        sections.append(
            {
                "kind": kind,
                "attributes": _read_attributes(m.group(2)),
                "lines": [],
            }
        )

    if held:
        _close_section()

    kinds = [s["kind"] for s in sections]
    last_content = -1
    for idx, k in enumerate(kinds):
        if k == "content":
            last_content = idx
    win = max(0, last_content)

    last_ctx = -1
    for idx, k in enumerate(kinds):
        if k == "context":
            last_ctx = idx

    context: Any = "\n".join(sections[last_ctx]["lines"]) if last_ctx > win else None
    if isinstance(context, str):
        try:
            context = json.loads(context)
        except Exception:
            pass

    winner = sections[win]
    return {
        "content": "\n".join(winner["lines"]),
        "context": context,
        "attributes": winner["attributes"],
        "end": end_at >= win,
    }


def build_message(
    content: str,
    context: Any = None,
    attributes: dict[str, str] | None = None,
    end: bool = True,
) -> str:
    """Wrap an OpenUI Lang program in `]]>openui:` protocol marker lines."""
    query = "&".join(f"{_encode_attr(k)}={_encode_attr(v)}" for k, v in (attributes or {}).items())
    out = f"{PREFIX}content{f'?{query}' if query else ''}\n{content}"
    if context is not None:
        ctx_body = context if isinstance(context, str) else json.dumps(context, separators=(",", ":"))
        out += f"\n{PREFIX}context\n{ctx_body}"
    return f"{out}\n{PREFIX}end" if end else out


def _marker_index(text: str) -> int:
    if "]]>" not in text:
        return -1
    quote_ch = ""
    escaped = False
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if quote_ch:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == quote_ch:
                quote_ch = ""
        elif c == "#" or (c == "/" and i + 1 < n and text[i + 1] == "/"):
            nl = text.find("\n", i)
            if nl < 0:
                return -1
            i = nl
        elif c in ('"', "'"):
            quote_ch = c
        elif text.startswith("]]>", i):
            return i
        i += 1
    return -1


def parse_response_bundle(response: str | None, streaming: bool = False) -> dict[str, Any]:
    """Strip protocol markers and optional `]]>openui:scripts` section from a response."""
    text = response or ""
    m = _CONTENT_LINE_RE.search(text)
    framed = bool(m) and (not streaming or m.group(1) == "\n")
    parsed = parse_message(_BARE_SCRIPTS_RE.sub(r"\g<0> ", text), streaming=streaming)
    program: str = parsed["content"]
    end: bool = parsed["end"]

    section = False
    scripts_ok = False
    at = _marker_index(program)
    if at >= 0 and program.startswith(_SCRIPTS_MARKER, at):
        section = True
        nl = program.find("\n", at)
        to = len(program)
        if nl >= 0:
            nxt = _marker_index(program[nl + 1 :])
            if nxt >= 0:
                to = nl + 1 + nxt
            try:
                hdr = json.loads(program[at + len(_SCRIPTS_MARKER) : nl])
                vals = json.loads(program[nl + 1 : to])
                if isinstance(hdr, dict) and isinstance(vals, list) and hdr.get("count") == len(vals):
                    scripts_ok = True
            except Exception:
                scripts_ok = False
        before = re.sub(r"\r?\n$", "", program[:at]) if at > 0 else ""
        after = program[to:]
        program = f"{before}\n{after}" if after else before

    if not framed and not section and not end:
        return {
            "program": program,
            "complete": True,
            "isBundle": False,
            "error": None,
        }

    err = "Invalid scripts bundle" if (section and not scripts_ok) else None
    return {
        "program": program,
        "complete": (err is None) and (end or not streaming or not framed),
        "isBundle": True,
        "error": None if streaming else err,
    }
