#!/usr/bin/env python3
"""G17c conditional-compilation adversaries and formal source mutations."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
TMP_ROOT = ROOT / ".tmp"
sys.path.insert(0, str(ROOT / "tests"))
import toolchain  # noqa: E402

toolchain.install()


class AdversaryError(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AdversaryError(message)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write(path: Path, data: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8")
    return path


def run(command: list[str], cwd: Path, timeout: int = 180,
        extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC",
                "TMPDIR": str(TMP_ROOT)})
    if extra_env:
        env.update(extra_env)
    return subprocess.run(command, cwd=cwd, env=env, capture_output=True,
                          timeout=timeout, check=False)


def tail(result: subprocess.CompletedProcess, limit: int = 8000) -> str:
    return (result.stdout + result.stderr).decode("utf-8", "replace")[-limit:]


def expect_syntax_ok(vm: str, source: Path, label: str) -> None:
    result = run([vm, "--syntax-only", str(source)], source.parent)
    require(result.returncode == 0,
            f"{label}: expected acceptance, got {result.returncode} {tail(result)}")


def expect_mode_ok(vm: str, source: Path, label: str, mode: str) -> None:
    result = run([vm, mode, str(source)], source.parent)
    require(result.returncode == 0,
            f"{label}: expected acceptance, got {result.returncode} {tail(result)}")


def expect_diag(vm: str, source: Path, code: str, line: int, column: int,
                label: str, mode: str = "--syntax-only",
                expected_file: str | None = None) -> None:
    result = run([vm, mode, "--diag-format=json", str(source)], source.parent)
    try:
        first_line = result.stderr.decode("utf-8").splitlines()[0]
        payload = json.loads(first_line)
    except (UnicodeDecodeError, json.JSONDecodeError, IndexError):
        payload = {}
    require(result.returncode == 1 and payload.get("code") == code and
            payload.get("line") == line and payload.get("col") == column and
            (expected_file is None or payload.get("file") == expected_file),
            f"{label}: expected {code} at {line}:{column}"
            f"{'' if expected_file is None else ' in ' + expected_file}, got "
            f"{result.returncode} {payload}")


def expect_stdout(vm: str, source: Path, expected: bytes, label: str,
                  conditions: tuple[str, ...] = (),
                  extra: list[str] | None = None, cwd: Path | None = None,
                  extra_env: dict[str, str] | None = None) -> None:
    command = [vm, *[f"--condition={name}" for name in conditions],
               *(extra or []), str(source)]
    result = run(command, cwd or source.parent, extra_env=extra_env)
    require(result.returncode == 0 and result.stdout == expected,
            f"{label}: expected stdout {expected!r}, got {result.returncode} "
            f"{result.stdout!r} {tail(result)}")


def raw_boundary_checks(vm: str, aot: str, base: Path) -> None:
    active = write(base / "raw-end-active.tc", """#program
#if true then
unsafe then
_ = asm.aarch64 then
end /// this is raw body, not the terminator
#end
var hidden: int32 = copy int32, 1
end
#end
""")
    expect_diag(vm, active, "TC_CE_SYNTAX", 5, 5,
                "raw end with comment is not a terminator")
    result = run([aot, "--syntax-only", str(active)], active.parent)
    require(result.returncode == 1 and b"TC_CE_SYNTAX" in result.stderr,
            f"AOT raw end boundary drifted: {result.returncode} {tail(result)}")

    inactive = write(base / "raw-end-inactive.tc", """#program
#if false then
unsafe then
_ = asm.aarch64 then
end /// not the terminator
#if true then
end
#end
""")
    expect_syntax_ok(vm, inactive, "inactive raw end with comment remains opaque")

    control = write(base / "raw-end-control.tc", """#program
unsafe then
_ = asm.aarch64 then
end /// not the terminator
""")
    expect_diag(vm, control, "TC_CE_SYNTAX", 4, 5,
                "raw end comment is an extra token, not a terminator")

    multiline = write(base / "raw-multiline.tc", """#program
#if true then
unsafe then
_ = asm.aarch64 \\
then
#if false then
#end
end
end
#end
""")
    expect_syntax_ok(vm, multiline, "continued asm header keeps body opaque")

    malformed = write(base / "raw-malformed-inactive.tc", """#program
#if false then
unsafe then
_ = asm.aarch64 then extra
#if true then
end
#end
""")
    expect_diag(vm, malformed, "TC_CE_COND_DIRECTIVE", 2, 1,
                "malformed inactive asm header does not hide directives")


def inactive_charset_checks(vm: str, base: Path) -> None:
    earlier_charset = write(base / "inactive-charset-first.tc", """#program
#if false then
" #if true then
#end
#end
""")
    expect_diag(vm, earlier_charset, "TC_CE_SYNTAX", 3, 1,
                "inactive charset error precedes later misplaced directive")

    earlier_directive = write(base / "inactive-directive-first.tc", """#program
#if false then
x #if true then "
#end
#end
""")
    expect_diag(vm, earlier_directive, "TC_CE_COND_DIRECTIVE", 3, 3,
                "misplaced directive precedes later inactive charset error")

    bad_header = write(base / "inactive-asm-charset.tc", """#program
#if false then
" _ = asm.aarch64 then
#if true then
end
#end
""")
    expect_diag(vm, bad_header, "TC_CE_SYNTAX", 3, 1,
                "inactive asm header still uses ordinary token charset")

    bad_header_directive = write(base / "inactive-asm-directive.tc", """#program
#if false then
x #if true then _ = asm.aarch64 then
#if true then
end
#end
""")
    expect_diag(vm, bad_header_directive, "TC_CE_COND_DIRECTIVE", 3, 3,
                "asm candidate does not hide a misplaced directive")


def expression_depth_checks(vm: str, base: Path) -> None:
    valid = (
        ("not false and true or false", True),
        ("(true or false) and false", False),
        ("not not true", True),
        ("defined(MISSING)", False),
        ("FOO or defined(MISSING)", True),
        ("false or FOO", True),
        ("not FOO", False),
        ("FOO and not defined(MISSING)", True),
    )
    for index, (expression, value) in enumerate(valid):
        source = write(base / f"expr-valid-{index}.tc", f"""#program
#if {expression} then
_ = writeln int32, 1
#else
_ = writeln int32, 2
#end
""")
        expect_stdout(vm, source, b"1\n" if value else b"2\n",
                      f"condition expression {expression!r}", ("FOO",))

    invalid = (
        ("1", "1", "TC_CE_COND_EXPRESSION"),
        ("true == false", "==", "TC_CE_COND_EXPRESSION"),
        ("true + false", "+", "TC_CE_COND_EXPRESSION"),
        ("f()", "(", "TC_CE_COND_EXPRESSION"),
        ("sizeof int32", "sizeof", "TC_CE_COND_EXPRESSION"),
        ("a.b", ".", "TC_CE_COND_EXPRESSION"),
        ("true and", "<end>", "TC_CE_COND_EXPRESSION"),
        ("defined(true)", "true", "TC_CE_COND_EXPRESSION"),
        ("defined(_)", "_", "TC_CE_COND_EXPRESSION"),
        ("not", "<end>", "TC_CE_COND_EXPRESSION"),
        ("MISSING + 1", "+", "TC_CE_COND_EXPRESSION"),
        ("not MISSING", "MISSING", "TC_CE_COND_UNKNOWN_NAME"),
        ("MISSING and false", "MISSING", "TC_CE_COND_UNKNOWN_NAME"),
        ("true or MISSING", "MISSING", "TC_CE_COND_UNKNOWN_NAME"),
    )
    for index, (expression, marker, code) in enumerate(invalid):
        source = write(base / f"expr-invalid-{index}.tc", f"""#program
#if {expression} then
_ = writeln int32, 1
#end
""")
        column = (len(expression) + 6 if marker == "<end>" else
                  expression.index(marker) + 5)
        expect_diag(vm, source, code, 2, column,
                    f"condition expression rejection {expression!r}")

    skipped = write(base / "expr-skipped-syntax.tc", """#program
#if true then
_ = writeln int32, 1
#else-if 1 then
_ = writeln int32, 2
#end
""")
    expect_diag(vm, skipped, "TC_CE_COND_EXPRESSION", 4, 10,
                "skipped else-if still checks expression syntax")

    unary64 = ("#program\n#if " + "not " * 64 + "true then\n"
               "_ = writeln int32, 1\n#end\n")
    expect_stdout(vm, write(base / "unary64.tc", unary64), b"1\n",
                  "64 unary condition operators")
    unary65 = ("#program\n#if " + "not " * 65 + "true then\n"
               "_ = writeln int32, 1\n#end\n")
    expect_diag(vm, write(base / "unary65.tc", unary65),
                "TC_CE_COND_DEPTH", 2, 261, "65 unary condition operators")

    mixed64 = ("#program\n#if " + "not (" * 32 + "true" + ")" * 32 +
               " then\n_ = writeln int32, 1\n#end\n")
    expect_stdout(vm, write(base / "mixed64.tc", mixed64), b"1\n",
                  "64 mixed unary and parenthesis levels")
    mixed66 = ("#program\n#if " + "not (" * 33 + "true" + ")" * 33 +
               " then\n_ = writeln int32, 1\n#end\n")
    expect_diag(vm, write(base / "mixed66.tc", mixed66),
                "TC_CE_COND_DEPTH", 2, 165, "66 mixed condition levels")

    inactive64 = ["#program", "#if false then"]
    inactive64.extend("#if true then" for _ in range(63))
    inactive64.extend("#end" for _ in range(64))
    expect_syntax_ok(vm, write(base / "inactive-depth64.tc",
                               "\n".join(inactive64) + "\n"),
                     "64 inactive condition groups")
    inactive65 = ["#program", "#if false then"]
    inactive65.extend("#if true then" for _ in range(64))
    inactive65.extend("#end" for _ in range(65))
    expect_diag(vm, write(base / "inactive-depth65.tc",
                          "\n".join(inactive65) + "\n"),
                "TC_CE_COND_DEPTH", 66, 1, "65 inactive condition groups")


def directive_state_checks(vm: str, base: Path) -> None:
    selected = write(base / "else-if-chain.tc", """#program
#if false then
_ = writeln int32, 0
#else-if false then
_ = writeln int32, 1
#else-if true then
_ = writeln int32, 2
#else
_ = writeln int32, 3
#end
""")
    expect_stdout(vm, selected, b"2\n", "else-if selects first true branch")

    empty = write(base / "empty-branches.tc", """#program
#if false then
#else-if false then
#else
#end
#if false then
#end
""")
    expect_syntax_ok(vm, empty, "empty and fully inactive branches")

    no_final_newline = write(base / "no-final-newline.tc",
                             "#program\n#if true then\nvar x: int32 = copy int32, 1\n#end")
    expect_syntax_ok(vm, no_final_newline, "conditional end at EOF")

    for name, newline in (("crlf", "\r\n"), ("cr", "\r")):
        source = write(base / f"directive-{name}.tc",
                       newline.join(["#program", "#if true then extra", "#end", ""]))
        expect_diag(vm, source, "TC_CE_COND_DIRECTIVE", 2, 15,
                    f"directive diagnostic with {name} line endings")

    duplicate_else = write(base / "inactive-duplicate-else.tc", """#program
#if false then
#if true then
#else
#else
#end
#end
""")
    expect_diag(vm, duplicate_else, "TC_CE_COND_DIRECTIVE", 5, 1,
                "inactive nested duplicate else is rejected")

    stray_end = write(base / "inactive-stray-end.tc", """#program
#if false then
#end
#end
""")
    expect_diag(vm, stray_end, "TC_CE_COND_DIRECTIVE", 4, 1,
                "inactive stray end is rejected")

    missing_end = write(base / "inactive-missing-end.tc", """#program
#if false then
#if true then
#end
""")
    expect_diag(vm, missing_end, "TC_CE_COND_DIRECTIVE", 2, 1,
                "inactive missing end points to earliest open group")

    nested_mode = write(base / "nested-mode.tc", """#program
#if false then
#program
#end
""")
    expect_diag(vm, nested_mode, "TC_CE_COND_DIRECTIVE", 3, 1,
                "mode directive inside a condition group is rejected")

    misplaced = write(base / "misplaced-directive.tc", """#program
x #if true then
""")
    expect_diag(vm, misplaced, "TC_CE_COND_DIRECTIVE", 2, 3,
                "known directive away from logical line start")

    inline_comment = write(base / "inline-comment.tc", """#program
var x: int32 = copy int32, 1 /// #if #end
""")
    expect_syntax_ok(vm, inline_comment, "directive camouflage in inline comment")

    unknown = write(base / "unknown-directive.tc", "#program\n#ifx true then\n")
    expect_diag(vm, unknown, "TC_CE_SYNTAX", 2, 1,
                "unknown hash directive is not a conditional directive")

    indented = write(base / "indented.tc", """#program
 \t#if true then /// accepted
var x: int32 = copy int32, 1
 \t#end /// accepted
""")
    expect_syntax_ok(vm, indented, "indent and trailing comments on directives")

    split_function = write(base / "split-function.tc", """#lib
public func f() \\
#if true then
void then
end
""")
    expect_diag(vm, split_function, "TC_CE_COND_DIRECTIVE", 3, 1,
                "condition group cannot split a continued function header")


def semantic_ct_checks(vm: str, base: Path) -> None:
    inactive = write(base / "inactive-sem-ct.tc", """#program
#if false then
var bad: int32 = missing
const BAD: int32 = div int32, 1, 0
#else
var good: int32 = copy int32, 1
#end
""")
    expect_mode_ok(vm, inactive, "inactive SEM and CT errors are suppressed",
                   "--static-only")

    active_sem = write(base / "active-sem.tc", """#program
#if true then
_ = writeln int32, missing
#end
""")
    expect_diag(vm, active_sem, "TC_CE_UNDEFINED_NAME", 3, 20,
                "selected SEM error keeps original position", "--static-only")

    active_ct = write(base / "active-ct.tc", """#program
#if true then
const BAD: int32 = div int32, 1, 0
#end
""")
    expect_diag(vm, active_ct, "TC_CE_CONST_DIV_ZERO", 3, 7,
                "selected CT error keeps declaration position", "--static-only")

    alternative = write(base / "alternative-name.tc", """#program
#if true then
var x: int32 = copy int32, 1
#else
var x: int32 = copy int32, 2
#end
""")
    expect_mode_ok(vm, alternative, "only selected declaration enters name scope",
                   "--static-only")

    duplicate = write(base / "selected-duplicate.tc", """#program
#if true then
var x: int32 = copy int32, 1
#end
#if true then
var x: int32 = copy int32, 2
#end
""")
    expect_diag(vm, duplicate, "TC_CE_DUPLICATE_NAME", 6, 5,
                "selected duplicate declaration is diagnosed", "--static-only")


def condition_set_checks(vm: str, base: Path) -> None:
    root = base / "condition-union"
    write(root / "tc.project", "\n".join([
        "tc-project 2", 'name = "condition-union"', 'source = "src"',
        'profile = "aarch64-linux-user"',
        *[f'condition = "M{i:03d}"' for i in range(128)]]) + "\n")
    source = write(root / "src/main.tc", """#program
#if M127 and C127 then
_ = writeln int32, 1
#else
_ = writeln int32, 2
#end
""")
    cli = tuple(f"C{i:03d}" for i in range(128))
    expect_stdout(vm, source, b"1\n", "256-name manifest/CLI union",
                  (*cli, "M000", "C000"), cwd=base)
    result = run([vm, *[f"--condition={name}" for name in cli],
                  "--condition=C128", str(source)], base)
    require(result.returncode == 2,
            f"257-name manifest/CLI union accepted: {tail(result)}")

    names = tuple(f"A{i:03d}" for i in range(256))
    expression = " and ".join(names)
    stress = write(base / "condition-256.tc", f"""#program
#if {expression} then
_ = writeln int32, 1
#else
_ = writeln int32, 2
#end
""")
    expect_stdout(vm, stress, b"1\n", "256 sorted prefix-sharing conditions",
                  tuple(reversed(names)) + ("A000", "A255"))
    missing = run([vm, *[f"--condition={name}" for name in names[:-1]],
                   "--diag-format=json", str(stress)], base)
    try:
        payload = json.loads(missing.stderr.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = {}
    require(missing.returncode == 1 and
            payload.get("code") == "TC_CE_COND_UNKNOWN_NAME" and
            payload.get("line") == 2 and
            payload.get("col") == expression.index("A255") + 5,
            f"256-condition missing-name position drifted: {payload}")

    long_name = "x" * 16384
    long_source = write(base / "condition-long.tc", f"""#program
#if {long_name} then
_ = writeln int32, 1
#else
_ = writeln int32, 2
#end
""")
    expect_stdout(vm, long_source, b"1\n", "16384-byte condition name",
                  (long_name,))
    expect_diag(vm, long_source, "TC_CE_COND_UNKNOWN_NAME", 2, 5,
                "16384-byte unknown condition name", expected_file=None)


def environment_determinism_checks(vm: str, aot: str, base: Path) -> None:
    source = write(base / "host-matrix.tc", """#program
#if defined(FOO) then
_ = writeln int32, 1
#else
_ = writeln int32, 0
#end
#if defined(TC_AOT) then
_ = writeln int32, 1
#else
_ = writeln int32, 0
#end
#if defined(TC_CHECKED) then
_ = writeln int32, 1
#else
_ = writeln int32, 0
#end
#if defined(PWD) then
_ = writeln int32, 1
#else
_ = writeln int32, 0
#end
""")
    poisoned = {"FOO": "1", "TC_AOT": "1", "TC_CHECKED": "1", "PWD": "/",
                "HOME": "/", "PATH": "/nonexistent", "TZ": "Pacific/Honolulu"}
    expect_stdout(vm, source, b"0\n0\n0\n0\n", "clean host environment")
    expect_stdout(vm, source, b"0\n0\n0\n0\n", "poisoned host environment",
                  extra_env=poisoned)

    other_cwd = base / "other-cwd"
    other_cwd.mkdir()
    expect_stdout(vm, source, b"0\n0\n0\n0\n", "cwd-independent selection",
                  extra=["--opt=O0"], cwd=other_cwd)
    expect_stdout(vm, source, b"0\n0\n0\n0\n", "optimization-independent E",
                  extra=["--opt=O2"], cwd=base)

    assembly = []
    for index, (opt, env) in enumerate((("O0", None), ("O0", poisoned),
                                        ("O2", None), ("O2", poisoned))):
        output = base / f"host-{index}.s"
        result = run([aot, f"--opt={opt}", "--emit=asm",
                      f"--output={output}", str(source)], base, extra_env=env)
        require(result.returncode == 0,
                f"AOT host determinism build failed: {tail(result)}")
        assembly.append(output.read_bytes())
    require(assembly[0] == assembly[1] and assembly[2] == assembly[3],
            "host environment changed AOT condition selection")


def module_checks(vm: str, aot: str, base: Path) -> None:
    root = base / "module-conditions"
    write(root / "tc.project", "\n".join([
        "tc-project 2", 'name = "module-conditions"', 'source = "src"',
        'profile = "aarch64-linux-user"']) + "\n")
    write(root / "src/lib.tc", """#lib
#if defined(FOO) then
public func f() int32 then
_ = return 1
end
#else
this is not valid TC
#end
""")
    source = write(root / "src/main.tc", """#program
#if defined(FOO) then
import lib
var x: int32 = call lib.f
#else
var x: int32 = copy int32, 2
#end
_ = writeln int32, x
""")
    expect_stdout(vm, source, b"1\n", "condition environment reaches imports",
                  ("FOO",), cwd=base)
    expect_stdout(vm, source, b"2\n", "unselected import is not loaded",
                  cwd=base)

    bad_lib = write(root / "src/bad.tc", "#lib\n#if true then extra\n#end\n")
    root_first = write(root / "src/root-first.tc", """#program
#if true then
import bad
#end
var x: int32 = copy int32, 1 / 2
""")
    expect_diag(vm, root_first, "TC_CE_SYNTAX", 5, 30,
                "root LEX error precedes imported conditional SYN",
                "--sem-only")
    import_first = write(root / "src/import-first.tc", """#program
import bad
_ = writeln int32, missing
""")
    expect_diag(vm, import_first, "TC_CE_COND_DIRECTIVE", 2, 15,
                "imported conditional SYN precedes root SEM",
                "--sem-only", "src/bad.tc")

    nested = base / "nested-prescan"
    write(nested / "tc.project", "\n".join([
        "tc-project 2", 'name = "nested-prescan"', 'source = "src"',
        'profile = "aarch64-linux-user"']) + "\n")
    write(nested / "src/a.tc", """#lib
#if defined(BAR) then
import b
#end
public const K: int32 = 1
""")
    target = write(nested / "src/b.tc", "#lib\npublic const K: int32 = 2\n")
    main = write(nested / "src/main.tc", """#program
#if FOO then
import a
#end
var x: int32 = copy int32, 1
""")
    before = target.read_bytes()
    result = run([aot, "--emit=asm", f"--output={target}",
                  "--condition=FOO", str(main)], nested)
    require(result.returncode == 0 and target.read_bytes() != before,
            f"inactive nested import alias was over-protected: {tail(result)}")
    target.write_bytes(before)
    result = run([aot, "--emit=asm", f"--output={target}",
                  "--condition=FOO", "--condition=BAR", str(main)], nested)
    require(result.returncode == 2 and target.read_bytes() == before,
            f"active nested import alias was not protected: {tail(result)}")


def behavior_checks(vm: str, aot: str, base: Path) -> None:
    comment = write(base / "comment.tc", "#program\n/// #if #end\n")
    expect_syntax_ok(vm, comment, "directive camouflage in comment")

    raw = write(base / "raw.tc", """#program
#if true then
unsafe then
_ = asm.aarch64 then
#end
end
end
#end
""")
    expect_syntax_ok(vm, raw, "directive camouflage in raw asm")

    inactive = write(base / "inactive.tc", """#program
#if false then
var bad: int32 =
#else
var good: int32 = copy int32, 1
#end
""")
    expect_syntax_ok(vm, inactive, "inactive branch tokenization leak")

    host = write(base / "host.tc", """#program
#if defined(FOO) then
_ = writeln int32, 1
#else
_ = writeln int32, 2
#end
""")
    env = os.environ.copy()
    env.update({"FOO": "1", "TC_W64": "1", "LC_ALL": "C", "LANG": "C",
                "TZ": "UTC", "TMPDIR": str(TMP_ROOT)})
    result = subprocess.run([vm, str(host)], cwd=base, env=env,
                            capture_output=True, timeout=60, check=False)
    require(result.returncode == 0 and result.stdout == b"2\n",
            f"host environment leaked into E: {result.stdout!r} {tail(result)}")

    skipped = write(base / "skipped.tc", """#program
#if true then
var x: int32 = copy int32, 1
#else-if MISSING then
var y: int32 = copy int32, 2
#end
""")
    expect_syntax_ok(vm, skipped, "unevaluated else-if name resolution")

    nested = write(base / "nested.tc", """#program
#if false then
#if MISSING then
var bad: int32 =
#end
#else
var good: int32 = copy int32, 1
#end
""")
    expect_syntax_ok(vm, nested, "inactive nested name resolution")

    depth64 = ["#program"]
    depth64.extend("#if true then" for _ in range(64))
    depth64.extend("#end" for _ in range(64))
    source64 = write(base / "depth64.tc", "\n".join(depth64) + "\n")
    expect_syntax_ok(vm, source64, "64-level condition group")
    depth65 = ["#program"]
    depth65.extend("#if true then" for _ in range(65))
    depth65.extend("#end" for _ in range(65))
    source65 = write(base / "depth65.tc", "\n".join(depth65) + "\n")
    expect_diag(vm, source65, "TC_CE_COND_DEPTH", 66, 1,
                "65-level condition group")

    expr64 = ("#program\n#if " + "(" * 64 + "true" + ")" * 64 +
              " then\nvar x: int32 = copy int32, 1\n#end\n")
    expect_syntax_ok(vm, write(base / "expr64.tc", expr64),
                     "64-level condition expression")
    expr65 = ("#program\n#if " + "(" * 65 + "true" + ")" * 65 +
              " then\nvar x: int32 = copy int32, 1\n#end\n")
    expect_diag(vm, write(base / "expr65.tc", expr65), "TC_CE_COND_DEPTH",
                2, 69, "65-level condition expression")

    lex_first = write(base / "lex-first.tc", """#program
var x: int32 = copy int32, 1 / 2
#if true then extra
#end
""")
    expect_diag(vm, lex_first, "TC_CE_SYNTAX", 2, 30,
                "earlier LEX error precedes conditional SYN")
    cond_first = write(base / "cond-first.tc", """#program
#if true then extra
var x: int32 = copy int32, 1 / 2
#end
""")
    expect_diag(vm, cond_first, "TC_CE_COND_DIRECTIVE", 2, 15,
                "earlier conditional SYN precedes later LEX")

    parser_first = write(base / "parser-first.tc", """#program
var x: int32 =
#if true then extra
#end
""")
    expect_diag(vm, parser_first, "TC_CE_VAR_MISSING_INIT", 2, 5,
                "earlier parser SYN precedes later conditional SYN")
    conditional_first = write(base / "conditional-first.tc", """#program
#if true then extra
var x: int32 =
#end
""")
    expect_diag(vm, conditional_first, "TC_CE_COND_DIRECTIVE", 2, 15,
                "earlier conditional SYN precedes later parser SYN")

    project = base / "aot-project"
    write(project / "tc.project", "\n".join([
        "tc-project 2", 'name = "aot-project"', 'source = "src"',
        'profile = "aarch64-linux-user"']) + "\n")
    imported = write(project / "src/active.tc",
                     "#lib\npublic const K: int32 = 1\n")
    main = write(project / "src/main.tc", """#program
#if defined(TC_AOT) then
import active
#end
var bad: int32 =
""")
    before = imported.read_bytes()
    result = run([aot, "--emit=asm", f"--output={imported}", str(main)], project)
    require(result.returncode == 2 and imported.read_bytes() == before,
            f"conditional import pre-scan drift: {result.returncode} {tail(result)}")

    raw_boundary_checks(vm, aot, base)
    inactive_charset_checks(vm, base)
    expression_depth_checks(vm, base)
    directive_state_checks(vm, base)
    semantic_ct_checks(vm, base)
    condition_set_checks(vm, base)
    environment_determinism_checks(vm, aot, base)
    module_checks(vm, aot, base)


MUTANTS = [
    {
        "id": "G17-MUT-19", "target": "directive camouflage in comment or raw asm",
        "expected_failure": "注释或 raw asm body 中的 #if/#end 不得改变 TC 条件状态。",
        "file": "src/frontend/conditional.c",
        "old": "        if (scanner.raw_skip) {",
        "new": "        if (0) {",
    },
    {
        "id": "G17-MUT-20", "target": "inactive branch tokenized",
        "expected_failure": "未选中分支不得产生普通 Token、导入或 SEM 诊断。",
        "file": "src/frontend/conditional.c",
        "old": "    if (active) {\n"
               "        memset(scanner->out->active + line->start, 1, line->end - line->start);\n"
               "    }",
        "new": "    (void)active;\n"
               "    memset(scanner->out->active + line->start, 1, line->end - line->start);",
    },
    {
        "id": "G17-MUT-21", "target": "host environment leakage",
        "expected_failure": "宿主环境、时间、随机数或未绑定路径不得进入条件环境。",
        "file": "src/frontend/conditional.c",
        "old": "#undef ENV_WORD\n    return 0;\n}",
        "new": "#undef ENV_WORD\n    return getenv(\"FOO\") != NULL;\n}",
    },
    {
        "id": "G17-MUT-22", "target": "conditional import pre-scan drift",
        "expected_failure": "AOT/tc --test 预扫描与前端必须看到同一选中 import 序列。",
        "file": "src/driver/aot_driver.c",
        "old": "        queue->selected_hashes[index] = lexed.selected_token_hash;\n"
               "    }\n"
               "    for (i = 0u; i + 1u < lexed.count; i++) {",
        "new": "        queue->selected_hashes[index] = lexed.selected_token_hash;\n"
               "    }\n"
               "    for (i = 0u; i >= lexed.count; i++) {",
    },
    {
        "id": "G17-MUT-23", "target": "unevaluated condition name resolution",
        "expected_failure": "未求值条件中的未知裸名称不得触发 TC_CE_COND_UNKNOWN_NAME。",
        "file": "src/frontend/conditional.c",
        "old": "    expr.evaluated = evaluated;",
        "new": "    (void)evaluated;\n    expr.evaluated = 1;",
    },
    {
        "id": "G17-MUT-24", "target": "conditional depth off-by-one",
        "expected_failure": "64 层必须接受，第 65 层必须报告 TC_CE_COND_DEPTH。",
        "file": "src/frontend/conditional.c",
        "old": "    if ((unsigned)expr->depth > TC_COND_MAX_DEPTH && !expr->depth_error) {",
        "new": "    if ((unsigned)expr->depth >= TC_COND_MAX_DEPTH && !expr->depth_error) {",
    },
]


def file_digest(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    return digest(path.read_bytes())


def atomic_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n",
                         encoding="utf-8")
    os.replace(temporary, path)


def execute_mutation(repo: Path, build: Path, item: dict, vm: Path, aot: Path,
                     commit: str, jobs: int) -> dict:
    path = repo / item["file"]
    original = path.read_bytes()
    old = item["old"].encode("utf-8")
    new = item["new"].encode("utf-8")
    require(original.count(old) == 1, f"{item['id']}: mutation anchor is not unique")
    before_vm = file_digest(vm)
    before_aot = file_digest(aot)
    record = {
        "schema": "tc-g17c-mutation-v1", "id": item["id"],
        "target": item["target"], "expected_failure": item["expected_failure"],
        "file": item["file"], "commit": commit, "killed": False,
        "kill_kind": None, "exit_code": 0, "anchor_sha256": digest(old),
        "mutant_sha256": digest(new), "command": [], "output": "",
    }
    try:
        path.write_bytes(original.replace(old, new, 1))
        future = time.time() + 5.0
        os.utime(path, (future, future))
        library = build / "src/libtc_core.a"
        if library.is_file():
            library.unlink()
        for binary in (vm, aot):
            if binary.is_file():
                binary.unlink()
        built = run(["cmake", "--build", str(build), "--target", "tc-vm",
                     "tc-aot", "-j", str(jobs)], repo)
        record["command"] = ["cmake", "--build", str(build), "--target",
                             "tc-vm", "tc-aot", "-j", str(jobs)]
        record["output"] = tail(built)
        if built.returncode != 0:
            record.update({"killed": True, "kill_kind": "build",
                           "exit_code": built.returncode})
            return record
        require(file_digest(vm) != before_vm or file_digest(aot) != before_aot,
                f"{item['id']}: mutant binaries did not change")
        command = [sys.executable,
                   str(repo / "tests/adversarial/conditional_adversary.py"),
                   "--behavior-only", "--tc-vm", str(vm), "--tc-aot", str(aot)]
        result = run(command, repo)
        record["command"] = command
        record["output"] = tail(result)
        record["exit_code"] = result.returncode
        require(result.returncode != 0, f"{item['id']}: mutant survived")
        require(result.returncode not in {124, 137, -9, -15},
                f"{item['id']}: infrastructure timeout or signal")
        record.update({"killed": True, "kill_kind": "test"})
        return record
    finally:
        path.write_bytes(original)
        future = time.time() + 5.0
        os.utime(path, (future, future))


def mutation_run(args: argparse.Namespace) -> int:
    output_dir = args.output_dir.resolve()
    try:
        output_dir.relative_to(TMP_ROOT.resolve())
    except ValueError as exc:
        raise AdversaryError("--output-dir must remain beneath .tmp/") from exc
    output_dir.mkdir(parents=True, exist_ok=True)
    vm = Path(args.tc_vm).resolve()
    aot = Path(args.tc_aot).resolve()
    with tempfile.TemporaryDirectory(prefix="g17c-baseline-", dir=TMP_ROOT) as tmp:
        behavior_checks(str(vm), str(aot), Path(tmp))
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                      text=True).strip()
    selected = list(MUTANTS)
    if args.only:
        names = set(args.only)
        known = {item["id"] for item in MUTANTS}
        require(names <= known, f"unknown mutation(s): {sorted(names - known)}")
        selected = [item for item in MUTANTS if item["id"] in names]
    records = []
    failures = []
    with tempfile.TemporaryDirectory(prefix="g17c-mutations-", dir=TMP_ROOT) as tmp:
        repo = Path(tmp) / "repo"
        shutil.copytree(ROOT, repo,
                        ignore=shutil.ignore_patterns(".git", ".tmp", "build",
                                                      "build-*", "__pycache__"))
        build = repo / ".tmp/build"
        clang = toolchain.which("clang")
        configured = run(["cmake", "-S", str(repo), "-B", str(build),
                          f"-DCMAKE_C_COMPILER={clang}",
                          "-DTC_ENABLE_AOT_TESTS=OFF",
                          "-DCMAKE_BUILD_TYPE=Release"], repo)
        if configured.returncode != 0:
            print(tail(configured), file=sys.stderr)
            return 1
        built = run(["cmake", "--build", str(build), "--target", "tc-vm",
                     "tc-aot", "-j", str(args.jobs)], repo)
        if built.returncode != 0:
            print(tail(built), file=sys.stderr)
            return 1
        mutant_vm = build / "src/driver/tc-vm"
        mutant_aot = build / "src/driver/tc-aot"
        for item in selected:
            try:
                record = execute_mutation(repo, build, item, mutant_vm,
                                          mutant_aot, commit, args.jobs)
            except (AdversaryError, OSError, subprocess.SubprocessError) as exc:
                failures.append(str(exc))
                print(f"FAIL: {exc}", file=sys.stderr)
                continue
            evidence = output_dir / "evidence" / f"{item['id']}.json"
            atomic_json(evidence, record)
            record["evidence"] = evidence.relative_to(output_dir).as_posix()
            record["sha256"] = file_digest(evidence)
            records.append(record)
            print(f"{item['id']}: killed by {record['kill_kind']}")
    summary = {
        "schema": "tc-g17c-mutations-v1", "commit": commit,
        "mutations": [{"id": item["id"], "target": item["target"],
                       "expected_failure": item["expected_failure"],
                       "killed": item["killed"], "kill_kind": item["kill_kind"],
                       "evidence": item["evidence"], "sha256": item["sha256"]}
                      for item in records],
        "result": "pass" if not failures and len(records) == len(selected) else "fail",
    }
    atomic_json(output_dir / "mutations.json", summary)
    return 0 if summary["result"] == "pass" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--behavior-only", action="store_true")
    parser.add_argument("--tc-vm")
    parser.add_argument("--tc-aot")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--only", action="append", default=[])
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.behavior_only:
            if not args.tc_vm or not args.tc_aot:
                parser.error("--behavior-only requires --tc-vm and --tc-aot")
            with tempfile.TemporaryDirectory(prefix="g17c-behavior-",
                                             dir=TMP_ROOT) as tmp:
                behavior_checks(str(Path(args.tc_vm).resolve()),
                                str(Path(args.tc_aot).resolve()), Path(tmp))
            print("adversarial.conditional: behavior checks passed")
            return 0
        if args.output_dir is None:
            parser.error("--output-dir is required")
        if not args.tc_vm or not args.tc_aot:
            parser.error("mutation mode requires --tc-vm and --tc-aot")
        if args.jobs < 1:
            parser.error("--jobs must be positive")
        return mutation_run(args)
    except (AdversaryError, OSError, subprocess.SubprocessError) as exc:
        print(f"adversarial.conditional: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
