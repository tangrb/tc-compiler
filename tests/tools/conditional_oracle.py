#!/usr/bin/env python3
"""Independent G17c condition-environment and selection oracle.

The oracle is deliberately pure Python and never imports or invokes the product
selector.  Expected values are derived from standard §2.8.
"""

from __future__ import annotations

from dataclasses import dataclass
import re

BUILTINS = {
    "TC_W32", "TC_W64", "TC_STATIC", "TC_VM", "TC_AOT", "TC_AARCH64",
    "TC_ARM32", "TC_RISCV32", "TC_LINUX_USER", "TC_BAREMETAL",
    "TC_CHECKED", "TC_UNCHECKED",
}
WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[()]|[^\s]")
DIRECTIVE_RE = re.compile(r"^\s*#(else-if|if|else|end)\b")


class OracleError(ValueError):
    pass


@dataclass(frozen=True)
class Diagnostic:
    code: str
    stage: str
    offset: int
    line: int
    column: int


@dataclass
class Selection:
    active_lines: list[int]
    imports: list[str]
    diagnostics: list[Diagnostic]


def environment(width: int, mode: str, checked: bool = False,
                target: str | None = None, platform: str | None = None,
                names: tuple[str, ...] = ()) -> frozenset[str]:
    if width not in (32, 64):
        raise OracleError("width must be 32 or 64")
    if mode not in ("static", "vm", "aot"):
        raise OracleError("invalid mode")
    result = {f"TC_W{width}", f"TC_{mode.upper()}",
              "TC_CHECKED" if checked else "TC_UNCHECKED"}
    if target is not None:
        result.add(f"TC_{target.upper()}")
    if platform is not None:
        result.add("TC_LINUX_USER" if platform == "linux-user" else "TC_BAREMETAL")
    result.update(names)
    if any(name.startswith("TC_") for name in names):
        raise OracleError("reserved caller condition")
    return frozenset(result)


def _tokens(text: str, base: int) -> list[tuple[str, int]]:
    return [(match.group(0), base + match.start()) for match in WORD_RE.finditer(text)]


def parse_expression(text: str, base: int = 0) -> tuple[object, list[tuple[str, int]], list[Diagnostic]]:
    tokens = _tokens(text, base)
    position = 0
    unknowns: list[tuple[str, int]] = []
    diagnostics: list[Diagnostic] = []

    def fail(code: str, offset: int) -> None:
        diagnostics.append(Diagnostic(code, "SYN", offset, 1, offset + 1))

    def peek(word: str | None = None) -> bool:
        nonlocal position
        return position < len(tokens) and (word is None or tokens[position][0] == word)

    def take(word: str | None = None) -> tuple[str, int]:
        nonlocal position
        if not peek(word):
            raise OracleError("unexpected end of condition expression")
        value = tokens[position]
        position += 1
        return value

    def parse_atom(depth: int) -> tuple[object, bool]:
        nonlocal position
        if not peek():
            fail("TC_CE_COND_EXPRESSION", tokens[-1][1] + len(tokens[-1][0]) if tokens else base)
            return (False, False)
        word, offset = tokens[position]
        if word == "(":
            if depth >= 64:
                fail("TC_CE_COND_DEPTH", offset)
            take()
            value = parse_or(depth + 1)
            if not peek(")"):
                fail("TC_CE_COND_EXPRESSION", tokens[position][1] if peek() else offset + 1)
            else:
                take()
            return value
        if word in ("not",):
            if depth >= 64:
                fail("TC_CE_COND_DEPTH", offset)
            take()
            value, valid = parse_atom(depth + 1)
            return (("not", value), valid)
        if word in ("true", "false"):
            take()
            return (word == "true", True)
        if word == "defined":
            take()
            if not peek("("):
                fail("TC_CE_COND_EXPRESSION", offset)
                return (False, False)
            take()
            if not peek() or tokens[position][0] in ("(", ")"):
                fail("TC_CE_COND_EXPRESSION", tokens[position][1] if peek() else offset + 6)
                return (False, False)
            name, name_offset = take()
            if name in {"true", "false", "not", "and", "or", "defined", "then"}:
                fail("TC_CE_COND_EXPRESSION", name_offset)
            if not peek(")"):
                fail("TC_CE_COND_EXPRESSION", tokens[position][1] if peek() else name_offset + len(name))
            else:
                take()
            return (("defined", name), True)
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", word) and word not in {
                "and", "or", "then", "var", "const", "struct", "enum", "func",
                "import", "public", "private", "readonly", "static", "label",
                "end", "unsafe", "void", "bool", "int8", "uint8", "int16",
                "uint16", "int32", "uint32", "int64", "uint64", "isize",
                "usize", "float32", "float64", "ptr", "fnptr", "nullptr",
                "inf", "nan", "Self", "add", "sub", "mul", "div", "mod",
                "neg", "abs", "shl", "shr", "xor", "eq", "ne", "lt", "le",
                "gt", "ge", "cast", "trunc", "bitcast", "copy", "load",
                "store", "memmove", "addr", "ptradd", "ptrsub", "ptrdiff",
                "ptreq", "ptrne", "ptrlt", "ptrle", "ptrgt", "ptrge",
                "funcaddr", "funceq", "funcne", "call", "call_indirect",
                "make", "sizeof", "br", "br_if", "switch", "return", "trap",
                "read", "write", "writeln"}:
            take()
            unknowns.append((word, offset))
            return (("name", word), True)
        fail("TC_CE_COND_EXPRESSION", offset)
        return (False, False)

    def parse_unary(depth: int) -> tuple[object, bool]:
        return parse_atom(depth)

    def parse_and(depth: int) -> tuple[object, bool]:
        nonlocal position
        value, valid = parse_unary(depth)
        while peek("and"):
            take()
            right, right_valid = parse_unary(depth)
            value = ("and", value, right)
            valid = valid and right_valid
        return value, valid

    def parse_or(depth: int) -> tuple[object, bool]:
        nonlocal position
        value, valid = parse_and(depth)
        while peek("or"):
            take()
            right, right_valid = parse_and(depth)
            value = ("or", value, right)
            valid = valid and right_valid
        return value, valid

    try:
        tree, valid = parse_or(0)
        if position != len(tokens):
            fail("TC_CE_COND_EXPRESSION", tokens[position][1])
            valid = False
    except OracleError:
        tree, valid = (False, False), False
        if position >= len(tokens):
            fail("TC_CE_COND_EXPRESSION", base + len(text))
    return tree, unknowns, diagnostics


def evaluate(tree: object, env: frozenset[str], resolve_unknown: bool = True) -> bool:
    if isinstance(tree, bool):
        return tree
    if not isinstance(tree, tuple):
        raise OracleError("invalid expression tree")
    op = tree[0]
    if op == "name":
        if tree[1] not in env and resolve_unknown:
            raise OracleError(f"unknown condition {tree[1]}")
        return tree[1] in env
    if op == "defined":
        return tree[1] in env
    if op == "not":
        return not evaluate(tree[1], env, resolve_unknown)
    if op == "and":
        left = evaluate(tree[1], env, resolve_unknown)
        right = evaluate(tree[2], env, resolve_unknown)
        return left and right
    if op == "or":
        left = evaluate(tree[1], env, resolve_unknown)
        right = evaluate(tree[2], env, resolve_unknown)
        return left or right
    raise OracleError("invalid expression operator")


def _line_column(source: str, offset: int) -> tuple[int, int]:
    line = source.count("\n", 0, offset) + 1
    start = source.rfind("\n", 0, offset) + 1
    return line, offset - start + 1


def _comment_start(line: str) -> int:
    return line.find("///")


def _content(line: str) -> str:
    end = _comment_start(line)
    return line if end < 0 else line[:end]


def _raw_end(line: str) -> bool:
    return line.strip(" \t") == "end"


def _asm_header(line: str) -> bool:
    content = _content(line).rstrip(" \t")
    return re.search(r"=\s*asm\.[A-Za-z_][A-Za-z0-9_]*", content) is not None and \
        re.search(r"(?:^|\s)then$", content) is not None


def select(source: str, env: frozenset[str]) -> Selection:
    lines = source.splitlines(keepends=True)
    active_lines: list[int] = []
    imports: list[str] = []
    diagnostics: list[Diagnostic] = []
    stack: list[dict[str, object]] = []
    raw = False
    raw_active = False
    offset = 0

    def add_diag(code: str, stage: str, at: int) -> None:
        line, column = _line_column(source, at)
        diagnostics.append(Diagnostic(code, stage, at, line, column))

    for index, physical in enumerate(lines):
        line = physical.rstrip("\r\n")
        line_offset = offset
        offset += len(physical)
        if raw:
            if raw_active:
                active_lines.append(index)
            if _raw_end(line):
                raw = False
            continue
        stripped = line.lstrip(" \t")
        if not stripped or stripped.startswith("///"):
            if not stack or bool(stack[-1]["active"]):
                active_lines.append(index)
            continue
        match = DIRECTIVE_RE.match(line)
        if match:
            keyword = match.group(1)
            keyword_start = line_offset + match.start(1)
            parent_active = not stack or bool(stack[-1]["active"])
            if keyword == "if":
                header = line[match.end():]
                then_match = re.search(r"(?:^|\s)then(?:\s|$)", header)
                if then_match is None:
                    add_diag("TC_CE_COND_EXPRESSION", "SYN", line_offset + len(line))
                else:
                    expression = header[:then_match.start()]
                    tail = header[then_match.end():]
                    if tail.strip(" \t"):
                        add_diag("TC_CE_COND_DIRECTIVE", "SYN",
                                 line_offset + match.end() + then_match.end())
                    tree, _unknowns, expr_diags = parse_expression(
                        expression, line_offset + match.end())
                    for diagnostic in expr_diags:
                        add_diag(diagnostic.code, diagnostic.stage, diagnostic.offset)
                    value = False
                    if parent_active and not expr_diags:
                        try:
                            value = evaluate(tree, env)
                        except OracleError as exc:
                            add_diag("TC_CE_COND_UNKNOWN_NAME", "SYN",
                                     line_offset + match.end() + expression.find(str(exc).split()[-1]))
                if len(stack) >= 64:
                    add_diag("TC_CE_COND_DEPTH", "SYN", keyword_start)
                stack.append({"parent": parent_active, "selected": parent_active and value,
                              "active": parent_active and value, "else": False,
                              "if": keyword_start})
            elif keyword == "else-if":
                if not stack or bool(stack[-1]["else"]):
                    add_diag("TC_CE_COND_DIRECTIVE", "SYN", keyword_start)
                else:
                    header = line[match.end():]
                    then_match = re.search(r"(?:^|\s)then(?:\s|$)", header)
                    if then_match is None:
                        add_diag("TC_CE_COND_EXPRESSION", "SYN", line_offset + len(line))
                    else:
                        expression = header[:then_match.start()]
                        tail = header[then_match.end():]
                        if tail.strip(" \t"):
                            add_diag("TC_CE_COND_DIRECTIVE", "SYN",
                                     line_offset + match.end() + then_match.end())
                        tree, _unknowns, expr_diags = parse_expression(
                            expression, line_offset + match.end())
                        for diagnostic in expr_diags:
                            add_diag(diagnostic.code, diagnostic.stage, diagnostic.offset)
                        evaluate_now = bool(stack[-1]["parent"]) and not bool(stack[-1]["selected"])
                        value = False
                        if evaluate_now and not expr_diags:
                            try:
                                value = evaluate(tree, env)
                            except OracleError as exc:
                                add_diag("TC_CE_COND_UNKNOWN_NAME", "SYN",
                                         line_offset + match.end() + expression.find(str(exc).split()[-1]))
                        stack[-1]["active"] = evaluate_now and value
                        stack[-1]["selected"] = bool(stack[-1]["selected"]) or value
            elif keyword == "else":
                if not stack or bool(stack[-1]["else"]) or _content(line[match.end():]).strip(" \t"):
                    add_diag("TC_CE_COND_DIRECTIVE", "SYN", keyword_start)
                else:
                    stack[-1]["else"] = True
                    stack[-1]["active"] = bool(stack[-1]["parent"]) and not bool(stack[-1]["selected"])
                    stack[-1]["selected"] = True
            else:
                if not stack or _content(line[match.end():]).strip(" \t"):
                    add_diag("TC_CE_COND_DIRECTIVE", "SYN", keyword_start)
                else:
                    stack.pop()
            continue
        active = not stack or bool(stack[-1]["active"])
        if _asm_header(line):
            raw = True
            raw_active = active
        if active:
            active_lines.append(index)
            import_match = re.match(r"\s*import\s+([A-Za-z_][A-Za-z0-9_.]*)", line)
            if import_match:
                imports.append(import_match.group(1))
    if stack:
        add_diag("TC_CE_COND_DIRECTIVE", "SYN", int(stack[0]["if"]))
    return Selection(active_lines, imports, diagnostics)


def selftest() -> None:
    env = environment(64, "vm", names=("FOO",))
    selected = select("#program\n#if FOO then\nimport a.b\n#else\nimport missing\n#end\n", env)
    assert selected.imports == ["a.b"]
    assert selected.active_lines == [0, 2]
    assert evaluate(parse_expression("not false and true or false")[0], env)
    assert not evaluate(parse_expression("(true or false) and false")[0], env)
    assert evaluate(parse_expression("defined(MISSING)")[0], env) is False
    unknown = select("#program\n#if false and MISSING then\nx\n#end\n", env)
    assert [item.code for item in unknown.diagnostics] == ["TC_CE_COND_UNKNOWN_NAME"]
    skipped = select("#program\n#if true then\nx\n#else-if MISSING then\ny\n#end\n", env)
    assert not skipped.diagnostics
    raw = select("#program\n#if false then\nunsafe then\n"
                 "_ = asm.aarch64 then\nend /// not the terminator\n"
                 "#if true then\nend\n#end\n", env)
    assert not raw.diagnostics
    print("conditional.oracle: all checks passed")


if __name__ == "__main__":
    selftest()
