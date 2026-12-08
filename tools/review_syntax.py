"""Python token colors for review scripts, emitted as text rather than HTML."""

from __future__ import annotations

import builtins
import io
import keyword
import tokenize


def script_tokens(source: str) -> list[list[dict[str, str]]]:
    lines = source.split("\n")
    colors = [[""] * len(line) for line in lines]
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        kind = ""
        if token.type == tokenize.NAME:
            if keyword.iskeyword(token.string):
                kind = "keyword"
            elif token.string in vars(builtins):
                kind = "builtin"
        else:
            kind = {
                tokenize.STRING: "string",
                tokenize.COMMENT: "comment",
                tokenize.NUMBER: "number",
                tokenize.OP: "operator",
            }.get(token.type, "")
        if not kind:
            continue
        for row in range(token.start[0] - 1, min(token.end[0], len(lines))):
            start = token.start[1] if row == token.start[0] - 1 else 0
            end = token.end[1] if row == token.end[0] - 1 else len(lines[row])
            colors[row][start:end] = [kind] * (end - start)
    result = []
    for line, tags in zip(lines, colors, strict=True):
        spans: list[dict[str, str]] = []
        for char, kind in zip(line, tags, strict=True):
            if spans and spans[-1]["kind"] == kind:
                spans[-1]["text"] += char
            else:
                spans.append({"text": char, "kind": kind})
        result.append(spans)
    return result
