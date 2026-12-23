#!/usr/bin/env python3
"""Independent DI reference and M2 SEM sparse-analysis acceptance checks."""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
MAX_DIAGNOSTICS = 4096


class DiTestError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise DiTestError(message)


@dataclass(frozen=True)
class Stmt:
    kind: str
    name: str = ""
    value: str = ""
    labels: tuple[str, ...] = ()


@dataclass
class Case:
    name: str
    stmts: list[Stmt]
    params: tuple[str, ...] | None = None
    struct: bool = False
    expected: str | None = None
    expected_name: str | None = None
    expected_linear: bool = False
    expected_candidates: int | None = None
    expect_impl_internal: bool = False
    library: bool = False


@dataclass
class Reference:
    candidates: set[str]
    dense_diags: list[tuple[int, str, str]]
    candidate_diags: list[tuple[int, str, str]]
    reachable: set[int]
    nnodes: int


def base_name(value: str) -> str:
    return value.split(".", 1)[0]


def declared_name(stmt: Stmt) -> str | None:
    if stmt.kind in {"var", "bool_var", "struct_var", "addr_decl", "copy_decl",
                     "ptr_copy_decl"}:
        return stmt.name
    return None


def target_name(stmt: Stmt) -> str | None:
    if stmt.kind in {"assign", "read_target", "field_assign"}:
        return base_name(stmt.name)
    return None


def escaped_name(stmt: Stmt) -> str | None:
    if stmt.kind == "addr_decl":
        return base_name(stmt.value)
    return None


def read_values(stmt: Stmt) -> list[str]:
    if stmt.kind in {"write", "field_read", "copy_decl", "ptr_copy_decl"}:
        return [stmt.value]
    if stmt.kind == "assign":
        return [stmt.value] if stmt.value else []
    if stmt.kind in {"br_if", "switch"}:
        return [stmt.value]
    return []


def render_case(case: Case) -> tuple[str, dict[tuple[int, str, str], tuple[int, int]]]:
    lines = ["#program"]
    locations: dict[tuple[int, str, str], tuple[int, int]] = {}

    def record(text: str, index: int, role: str, name: str,
               start: int = 0) -> None:
        column = text.find(name, start)
        require(column >= 0, f"{case.name}: cannot locate {name} in {text!r}")
        locations[(index, role, name)] = (len(lines) + 1,
                                          column + len(indent) + 1)

    if case.struct:
        lines.extend(["struct S then", "    var f: int32", "end"])

    function = case.params is not None
    if function:
        params = ", ".join(f"{name}: int32" for name in case.params or ())
        visibility = "public " if case.library else ""
        lines.append(f"{visibility}func f({params}) void then")
    indent = "    " if function else ""

    for index, stmt in enumerate(case.stmts):
        kind = stmt.kind
        if kind == "var":
            text = f"var {stmt.name}: int32 = copy int32, 1"
        elif kind == "bool_var":
            text = f"var {stmt.name}: bool = copy bool, true"
        elif kind == "struct_var":
            text = f"var {stmt.name}: S = make S, 1"
        elif kind == "addr_decl":
            text = f"var {stmt.name}: ptr<int32> = addr int32, {stmt.value}"
            record(text, index, "escape", base_name(stmt.value))
        elif kind == "copy_decl":
            text = f"var {stmt.name}: int32 = copy int32, {stmt.value}"
            record(text, index, "read", base_name(stmt.value))
        elif kind == "ptr_copy_decl":
            text = f"var {stmt.name}: ptr<int32> = copy ptr<int32>, {stmt.value}"
            record(text, index, "read", base_name(stmt.value),
                   text.rfind(",") + 1)
        elif kind == "label":
            text = f"label {stmt.name}:"
        elif kind == "br":
            text = f"_ = br {stmt.name}"
        elif kind == "br_if":
            text = f"_ = br_if {stmt.value}, {stmt.name}"
            record(text, index, "read", base_name(stmt.value))
        elif kind == "switch":
            text = f"_ = switch {stmt.value}, {', '.join(stmt.labels)}"
            record(text, index, "read", base_name(stmt.value))
        elif kind == "trap":
            text = "_ = trap"
        elif kind == "return":
            text = "_ = return"
        elif kind == "write":
            text = f"_ = write int32, {stmt.value}"
            record(text, index, "read", base_name(stmt.value))
        elif kind == "field_read":
            text = f"_ = write int32, {stmt.value}"
            record(text, index, "read", base_name(stmt.value))
        elif kind == "assign":
            text = f"{stmt.name} = copy int32, {stmt.value or '2'}"
            record(text, index, "target", base_name(stmt.name))
            if stmt.value:
                record(text, index, "read", base_name(stmt.value), len(stmt.name) + 3)
        elif kind == "read_target":
            text = f"{stmt.name} = read int32"
            record(text, index, "target", base_name(stmt.name))
        elif kind == "field_assign":
            text = f"{stmt.name} = copy int32, 2"
            record(text, index, "target", base_name(stmt.name))
        else:
            raise DiTestError(f"{case.name}: unsupported statement {kind}")
        lines.append(indent + text)

    if function:
        lines.append("end")
    return "\n".join(lines) + "\n", locations


def build_reference(case: Case) -> Reference:
    labels = {stmt.name: index for index, stmt in enumerate(case.stmts)
              if stmt.kind == "label"}
    declared = {declared_name(stmt) for stmt in case.stmts
                if declared_name(stmt) is not None}
    params = set(case.params or ())
    dense = declared - params

    nnodes = len(case.stmts)
    end = nnodes
    succs: list[list[int]] = []
    for index, stmt in enumerate(case.stmts):
        following = index + 1 if index + 1 < nnodes else end
        if stmt.kind == "br":
            require(stmt.name in labels, f"{case.name}: unknown label {stmt.name}")
            edges = [labels[stmt.name]]
        elif stmt.kind == "br_if":
            require(stmt.name in labels, f"{case.name}: unknown label {stmt.name}")
            edges = [labels[stmt.name], following]
        elif stmt.kind == "switch":
            require(all(label in labels for label in stmt.labels),
                    f"{case.name}: unknown switch label")
            edges = [labels[label] for label in stmt.labels]
        elif stmt.kind in {"trap", "return"}:
            edges = []
        else:
            edges = [following]
        succs.append(edges)

    preds: list[list[int]] = [[] for _ in range(nnodes + 1)]
    for index, edges in enumerate(succs):
        for target in edges:
            preds[target].append(index)
    reachable: set[int] = set()
    pending = [0] if nnodes else []
    while pending:
        node = pending.pop()
        if node in reachable:
            continue
        reachable.add(node)
        if node != end:
            pending.extend(succs[node])

    candidates = set()
    for node in reachable:
        if node == end:
            continue
        stmt = case.stmts[node]
        for value in read_values(stmt):
            base = base_name(value)
            if base in dense:
                candidates.add(base)
        target = target_name(stmt)
        if target in dense:
            candidates.add(target)
        escaped = escaped_name(stmt)
        if escaped in dense:
            candidates.add(escaped)

    def fixed_point(universe: set[str]) -> tuple[dict[int, set[str]], dict[int, set[str]]]:
        incoming = {node: set() for node in range(nnodes + 1)}
        outgoing = {node: set() for node in range(nnodes + 1)}
        for node in reachable:
            if node == end:
                continue
            incoming[node] = set() if node == 0 else set(universe)
            outgoing[node] = set(universe) if node != 0 else set()
        changed = True
        while changed:
            changed = False
            for node in sorted(reachable):
                if node == end:
                    continue
                if node == 0:
                    new_in = set()
                else:
                    new_in = set(universe)
                    for pred in preds[node]:
                        if pred in reachable:
                            new_in &= outgoing[pred]
                new_out = set(new_in)
                name = declared_name(case.stmts[node])
                if name in universe:
                    new_out.add(name)
                if new_in != incoming[node] or new_out != outgoing[node]:
                    incoming[node] = new_in
                    outgoing[node] = new_out
                    changed = True
        return incoming, outgoing

    def diagnostics(universe: set[str]) -> list[tuple[int, str, str]]:
        incoming, _ = fixed_point(universe)
        found: list[tuple[int, str, str]] = []
        for node in sorted(reachable):
            if node == end:
                continue
            stmt = case.stmts[node]
            target = target_name(stmt)
            if target in universe and target not in incoming[node]:
                found.append((node, "target", target))
            for value in read_values(stmt):
                name = base_name(value)
                if name in universe and name not in incoming[node]:
                    found.append((node, "read", name))
        return found

    dense_diags = diagnostics(dense)
    candidate_diags = diagnostics(candidates)
    require(dense_diags == candidate_diags,
            f"{case.name}: dense and candidate reference results differ")
    return Reference(candidates, dense_diags, candidate_diags, reachable, nnodes)


def make_cases() -> list[Case]:
    cases = [
        Case("linear-ok", [Stmt("var", "x"), Stmt("write", value="x")],
             expected_candidates=1, expected_linear=True),
        Case("linear-addr", [Stmt("var", "x"),
                             Stmt("addr_decl", "p", "x"),
                             Stmt("ptr_copy_decl", "q", "p")],
             expected_candidates=2, expected_linear=True),
        Case("candidate-filter", [Stmt("var", f"v{i}") for i in range(300)] +
             [Stmt("var", "x"), Stmt("write", value="x")],
             expected_candidates=1, expected_linear=True),
        Case("branch-uninitialized", [Stmt("br", "L"), Stmt("var", "x"),
                                      Stmt("label", "L"), Stmt("write", value="x")],
             expected="TC_CE_UNINITIALIZED", expected_name="x",
             expected_candidates=1),
        Case("join-uninitialized", [Stmt("bool_var", "c"),
                                    Stmt("br_if", "L", "c"),
                                    Stmt("br", "M"), Stmt("label", "L"),
                                    Stmt("var", "x"), Stmt("label", "M"),
                                    Stmt("write", value="x")],
             expected="TC_CE_UNINITIALIZED", expected_name="x",
             expected_candidates=2),
        Case("loop-uninitialized", [Stmt("label", "L"),
                                    Stmt("br_if", "B", "true"),
                                    Stmt("br", "E"), Stmt("label", "B"),
                                    Stmt("var", "x"), Stmt("br", "L"),
                                    Stmt("label", "E"), Stmt("write", value="x")],
             expected="TC_CE_UNINITIALIZED", expected_name="x",
             expected_candidates=1),
        Case("switch-uninitialized", [Stmt("var", "c"),
                                      Stmt("switch", "A", "c", ("A", "B")),
                                      Stmt("label", "A"), Stmt("var", "x"),
                                      Stmt("br", "E"), Stmt("label", "B"),
                                      Stmt("br", "E"), Stmt("label", "E"),
                                      Stmt("write", value="x")],
             expected="TC_CE_UNINITIALIZED", expected_name="x",
             expected_candidates=2),
        Case("target-uninitialized", [Stmt("br", "L"), Stmt("var", "x"),
                                      Stmt("label", "L"), Stmt("assign", "x", "2")],
             expected="TC_CE_UNINITIALIZED", expected_name="x",
             expected_candidates=1),
        Case("read-target-uninitialized", [Stmt("br", "L"), Stmt("var", "x"),
                                           Stmt("label", "L"),
                                           Stmt("read_target", "x")],
             expected="TC_CE_UNINITIALIZED", expected_name="x",
             expected_candidates=1),
        Case("field-read-uninitialized", [Stmt("br", "L"),
                                          Stmt("struct_var", "s"),
                                          Stmt("label", "L"),
                                          Stmt("field_read", value="s.f")],
             struct=True, expected="TC_CE_UNINITIALIZED", expected_name="s",
             expected_candidates=1),
        Case("field-target-uninitialized", [Stmt("br", "L"),
                                            Stmt("struct_var", "s"),
                                            Stmt("label", "L"),
                                            Stmt("field_assign", "s.f")],
             struct=True, expected="TC_CE_UNINITIALIZED", expected_name="s",
             expected_candidates=1),
        Case("addr-legal", [Stmt("br", "L"), Stmt("var", "x"),
                            Stmt("label", "L"), Stmt("addr_decl", "p", "x")],
             expected_candidates=1),
        Case("unreachable", [Stmt("br", "E"), Stmt("var", "x"),
                             Stmt("write", value="x"), Stmt("label", "E")],
             expected_candidates=0),
        Case("trap-path", [Stmt("bool_var", "c"), Stmt("br_if", "A", "c"),
                           Stmt("trap"), Stmt("label", "A"),
                           Stmt("var", "x"), Stmt("label", "M"),
                           Stmt("write", value="x")],
             expected_candidates=2),
        Case("parameter-initialized", [Stmt("write", value="p")],
             params=("p",), expected_candidates=0, expected_linear=True,
             library=True),
    ]
    many: list[Stmt] = [Stmt("bool_var", "flag"), Stmt("br_if", "END", "flag")]
    for index in range(3000):
        name = f"v{index}"
        many.extend([Stmt("var", name), Stmt("write", value=name)])
    many.append(Stmt("label", "END"))
    cases.append(Case("chunked-many", many, expected_candidates=3001))
    ordered: list[Stmt] = [Stmt("br", "L")]
    ordered.extend(Stmt("var", f"v{i}") for i in range(300))
    ordered.append(Stmt("label", "L"))
    ordered.append(Stmt("write", value="v299"))
    ordered.extend(Stmt("write", value=f"v{i}") for i in range(300))
    cases.append(Case("chunked-diagnostic-order", ordered,
                      expected="TC_CE_UNINITIALIZED", expected_name="v299",
                      expected_candidates=300))
    target_read: list[Stmt] = [Stmt("br", "L")]
    target_read.extend(Stmt("var", f"v{i}") for i in range(300))
    target_read.append(Stmt("label", "L"))
    target_read.append(Stmt("assign", "v299", "v0"))
    target_read.extend(Stmt("write", value=f"v{i}") for i in range(300))
    cases.append(Case("chunked-target-read-order", target_read,
                      expected="TC_CE_UNINITIALIZED", expected_name="v299",
                      expected_candidates=300))
    for count in (4095, 4096, 4097):
        stmts = [Stmt("br", "L"), Stmt("var", "x"), Stmt("label", "L")]
        stmts.extend(Stmt("write", value="x") for _ in range(count))
        cases.append(Case(f"diagnostic-limit-{count}", stmts,
                          expected="TC_CE_UNINITIALIZED", expected_name="x",
                          expected_candidates=1,
                          expect_impl_internal=count > MAX_DIAGNOSTICS))
    return cases


def make_fuzz_case(seed: int) -> Case:
    rng = random.Random(seed)
    count = rng.randint(2, 40)
    names = [f"v{i}" for i in range(count)]
    bool_names = [f"b{i}" for i in range(rng.randint(0, min(4, count)))]
    prefix: list[Stmt] = []
    skipped: list[Stmt] = []
    split = rng.randint(0, count)
    for index, name in enumerate(names):
        (prefix if index < split else skipped).append(Stmt("var", name))
    for name in bool_names:
        (prefix if rng.randrange(2) else skipped).append(Stmt("bool_var", name))
    if count >= 2 and rng.randrange(2):
        skipped.append(Stmt("addr_decl", "p", names[0]))
        skipped.append(Stmt("ptr_copy_decl", "q", "p"))
    labels = [f"L{i}" for i in range(rng.randint(1, 8))]
    body: list[Stmt] = [Stmt("label", label) for label in labels]
    emitted_r = False
    for _ in range(rng.randint(5, 90)):
        choice = rng.randrange(10)
        if choice == 0:
            body.append(Stmt("write", value=rng.choice(names)))
        elif choice == 1:
            body.append(Stmt("br", rng.choice(labels)))
        elif choice == 2:
            body.append(Stmt("br_if", rng.choice(labels),
                             rng.choice(bool_names + ["true"])))
        elif choice == 3:
            targets = tuple(rng.choice(labels)
                            for _ in range(rng.randint(1, 4)))
            body.append(Stmt("switch", "S", rng.choice(names + ["1"]), targets))
        elif choice == 4:
            body.append(Stmt("write", value=rng.choice(names)))
        elif choice == 5:
            body.append(Stmt("assign", rng.choice(names),
                             rng.choice(names + ["2"])))
        elif choice == 6:
            body.append(Stmt("read_target", rng.choice(names)))
        elif choice == 7 and not emitted_r and "p" in {s.name for s in skipped}:
            body.append(Stmt("ptr_copy_decl", "r", "p"))
            emitted_r = True
        elif choice == 8:
            body.append(Stmt("trap"))
        else:
            body.append(Stmt("write", value=rng.choice(names)))
    case = Case(f"fuzz-{seed}",
                prefix + [Stmt("br", labels[0])] + skipped + body)
    reference = build_reference(case)
    case.expected_candidates = len(reference.candidates)
    case.expected_linear = False
    if reference.dense_diags:
        case.expected = "TC_CE_UNINITIALIZED"
        case.expected_name = reference.dense_diags[0][2]
    return case


def validate_expectation(case: Case, reference: Reference) -> None:
    if case.expect_impl_internal:
        require(len(reference.dense_diags) > MAX_DIAGNOSTICS,
                f"{case.name}: reference did not exceed the diagnostic limit")
    elif case.expected is None:
        require(not reference.dense_diags,
                f"{case.name}: reference unexpectedly reports {reference.dense_diags[:1]}")
    else:
        require(bool(reference.dense_diags),
                f"{case.name}: reference missing {case.expected}")
        first = reference.dense_diags[0]
        require(first[2] == case.expected_name,
                f"{case.name}: reference first name {first[2]} != {case.expected_name}")
    if case.expected_candidates is not None:
        require(len(reference.candidates) == case.expected_candidates,
                f"{case.name}: candidate count {len(reference.candidates)} != "
                f"{case.expected_candidates}")
    linear = not any(stmt.kind in {"br", "br_if", "switch"} for stmt in case.stmts)
    require(linear == case.expected_linear,
            f"{case.name}: linear expectation {case.expected_linear} != {linear}")


def run_command(command: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.update({"LC_ALL": "C", "LANG": "C", "TZ": "UTC"})
    env.pop("TC_FRONTEND_MEMORY_STATS_OUT", None)
    return subprocess.run(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                          text=True, capture_output=True, timeout=timeout,
                          check=False)


def parse_json_lines(text: str) -> list[dict]:
    values = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except ValueError as exc:
            raise DiTestError(f"invalid JSON line {line!r}: {exc}") from exc
        require(isinstance(value, dict), "diagnostic JSON line is not an object")
        values.append(value)
    return values


def check_cli(case: Case, source: Path, locations: dict, reference: Reference,
              tc_vm: Path, profile: str, timeout: int) -> dict:
    command = [str(tc_vm), "--sem-only", "--diag-format=json",
               f"--profile={profile}", str(source)]
    result = run_command(command, timeout)
    if case.expect_impl_internal:
        require(result.returncode == 71,
                f"{case.name}: expected internal exit 71, got {result.returncode}: "
                f"{result.stderr.strip()}")
        return {"returncode": result.returncode, "internal": True}
    if case.expected is None:
        require(result.returncode == 0,
                f"{case.name}: expected success, got {result.returncode}: "
                f"{result.stderr.strip()}")
        require(not result.stderr.strip(),
                f"{case.name}: successful SEM produced stderr {result.stderr!r}")
        return {"returncode": 0, "code": None}
    require(result.returncode == 1,
            f"{case.name}: expected diagnostic exit 1, got {result.returncode}: "
            f"{result.stderr.strip()}")
    records = parse_json_lines(result.stderr)
    errors = [item for item in records if item.get("severity") == "error"]
    require(bool(errors), f"{case.name}: no error JSON record")
    first = errors[0]
    node, role, name = reference.dense_diags[0]
    line, column = locations[(node, role, name)]
    require(first.get("code") == case.expected,
            f"{case.name}: code {first.get('code')} != {case.expected}")
    require(first.get("stage") == "SEM",
            f"{case.name}: stage {first.get('stage')} != SEM")
    require((first.get("line"), first.get("col")) == (line, column),
            f"{case.name}: position {(first.get('line'), first.get('col'))} != "
            f"{(line, column)}")
    return {"returncode": 1, "code": first["code"],
            "line": line, "col": column}


def check_diag_order(case: Case, source: Path, locations: dict,
                     reference: Reference, probe: Path, profile: str,
                     timeout: int) -> dict:
    result = run_command([str(probe), "diag-order", str(source), profile], timeout)
    try:
        payload = json.loads(result.stdout)
    except ValueError as exc:
        raise DiTestError(f"{case.name}: diag-order probe returned invalid JSON: "
                          f"{result.stdout!r} / {result.stderr!r}") from exc
    require(result.returncode == 0, f"{case.name}: diag-order probe failed")
    require(payload.get("status") == 1 and payload.get("impl") == 0,
            f"{case.name}: diag-order status mismatch: {payload}")
    diags = payload.get("diags")
    require(isinstance(diags, list) and len(diags) == len(reference.dense_diags),
            f"{case.name}: diag-order count mismatch")
    previous = 0
    for index, (item, expected) in enumerate(zip(diags, reference.dense_diags)):
        node, role, name = expected
        line, column = locations[(node, role, name)]
        sequence = item.get("sequence")
        require(type(sequence) is int and sequence > previous,
                f"{case.name}: diagnostic sequence is not strictly increasing")
        require(item.get("code") == "TC_CE_UNINITIALIZED" and
                (item.get("line"), item.get("col")) == (line, column),
                f"{case.name}: diagnostic order mismatch at {index}: {item}")
        previous = sequence
    return {"count": len(diags), "first_sequence": diags[0]["sequence"],
            "last_sequence": diags[-1]["sequence"]}


def check_probe(case: Case, source: Path, reference: Reference,
                probe: Path, profile: str, timeout: int,
                require_m2: bool) -> dict:
    result = run_command([str(probe), "sem", str(source), profile], timeout)
    try:
        payload = json.loads(result.stdout)
    except ValueError as exc:
        raise DiTestError(f"{case.name}: probe returned invalid JSON: "
                          f"{result.stdout!r} / {result.stderr!r}") from exc
    require(isinstance(payload, dict), f"{case.name}: probe JSON is not an object")
    expected_status = 2 if case.expect_impl_internal else (1 if case.expected else 0)
    require(payload.get("status") == expected_status,
            f"{case.name}: probe status {payload.get('status')} != {expected_status}")
    expected_impl = 5 if case.expect_impl_internal else 0
    require(payload.get("impl") == expected_impl,
            f"{case.name}: probe impl {payload.get('impl')} != {expected_impl}")
    di = payload.get("sem_di")
    require(isinstance(di, dict), f"{case.name}: missing sem_di telemetry")
    require(set(di) == {"candidate_locals", "blocks", "pool_bytes",
                        "linear_fast_path"},
            f"{case.name}: unexpected sem_di fields {set(di)}")
    for key in ("candidate_locals", "blocks", "pool_bytes"):
        require(type(di[key]) is int and di[key] >= 0,
                f"{case.name}: invalid sem_di.{key}")
    require(type(di["linear_fast_path"]) is bool,
            f"{case.name}: linear_fast_path is not boolean")
    require(di["candidate_locals"] >= len(reference.candidates),
            f"{case.name}: telemetry candidates {di['candidate_locals']} < "
            f"reference {len(reference.candidates)}")
    if reference.candidates:
        require(di["blocks"] >= 1 and di["pool_bytes"] >= 0,
                f"{case.name}: invalid non-empty DI pool telemetry")
    if require_m2:
        require(di["candidate_locals"] == len(reference.candidates),
                f"{case.name}: M2 candidates {di['candidate_locals']} != "
                f"{len(reference.candidates)}")
        require(di["linear_fast_path"] == case.expected_linear,
                f"{case.name}: M2 linear flag {di['linear_fast_path']} != "
                f"{case.expected_linear}")
        if case.name == "chunked-many":
            declared = sum(declared_name(stmt) is not None for stmt in case.stmts)
            words = (declared + 63) // 64
            dense_pool = 2 * (reference.nnodes + 1) * words * 8
            require(di["blocks"] > 1,
                    f"{case.name}: M2 chunking did not create multiple blocks")
            require(di["pool_bytes"] < dense_pool,
                    f"{case.name}: M2 pool {di['pool_bytes']} is not below dense "
                    f"{dense_pool}")
            sem_peak = payload.get("stages", {}).get("sem", {}).get("peak")
            require(type(sem_peak) is int and sem_peak < dense_pool,
                    f"{case.name}: M2 SEM peak {sem_peak} is not below dense "
                    f"pool {dense_pool}")
    return di


def check_multi_unit_order(work: Path, probe: Path, profile: str,
                           timeout: int) -> dict:
    lib_path = work / "multi_lib.tc"
    root_path = work / "multi_root.tc"
    lib_path.write_text(
        "#lib\n"
        "public func f() void then\n"
        "    _ = br L\n"
        "    var x: int32 = copy int32, 0\n"
        "    label L:\n"
        "    x = copy int32, x\n"
        "end\n"
        "public func g() void then\n"
        "    _ = br M\n"
        "    var y: int32 = copy int32, 0\n"
        "    label M:\n"
        "    y = copy int32, y\n"
        "end\n",
        encoding="utf-8")
    root_path.write_text("#program\nimport multi_lib\n", encoding="utf-8")
    result = run_command([str(probe), "diag-order", str(root_path), profile],
                         timeout)
    require(result.returncode == 0,
            f"multi-unit diag-order probe failed: {result.stderr.strip()}")
    try:
        payload = json.loads(result.stdout)
    except ValueError as exc:
        raise DiTestError("multi-unit diag-order probe returned invalid JSON") from exc
    diags = payload.get("diags")
    expected = [(6, 5), (6, 21), (12, 5), (12, 21)]
    require(isinstance(diags, list) and len(diags) == len(expected),
            f"multi-unit diagnostic count mismatch: {payload}")
    previous = 0
    for index, (item, position) in enumerate(zip(diags, expected)):
        sequence = item.get("sequence")
        require(type(sequence) is int and sequence > previous,
                f"multi-unit diagnostic sequence is not strictly increasing at {index}: "
                f"{item}")
        require(item.get("code") == "TC_CE_UNINITIALIZED" and
                (item.get("line"), item.get("col")) == position,
                f"multi-unit diagnostic order mismatch at {index}: {item}")
        previous = sequence
    return {"count": len(diags), "first_sequence": diags[0]["sequence"],
            "last_sequence": diags[-1]["sequence"]}


def write_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                         encoding="utf-8")
    temporary.replace(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", required=True, type=Path)
    parser.add_argument("--profile", default="aarch64-linux-user")
    parser.add_argument("--work-dir", type=Path,
                        default=ROOT / ".tmp/frontend_memory/di")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--require-m2", action="store_true")
    parser.add_argument("--case", action="append", default=[])
    parser.add_argument("--fuzz-count", type=int, default=0)
    parser.add_argument("--fuzz-seed", type=int, default=0)
    args = parser.parse_args(argv)
    tc_vm = args.build_dir / "src/driver/tc-vm"
    probe = args.build_dir / "tests/tc_frontend_memory_probe"
    require(tc_vm.is_file(), f"tc-vm is missing: {tc_vm}")
    require(probe.is_file(), f"frontend memory probe is missing: {probe}")
    require(args.timeout > 0, "timeout must be positive")
    require(args.fuzz_count >= 0, "fuzz count must be nonnegative")
    args.work_dir.mkdir(parents=True, exist_ok=True)
    selected = set(args.case)
    base_cases = make_cases()
    cases = [case for case in base_cases if not selected or case.name in selected]
    if args.fuzz_count:
        cases.extend(make_fuzz_case(args.fuzz_seed + index)
                     for index in range(args.fuzz_count))
    require(bool(cases), "no selected DI cases")
    require(selected <= {case.name for case in base_cases},
            f"unknown case selection: {sorted(selected - {case.name for case in base_cases})}")

    results = []
    with tempfile.TemporaryDirectory(prefix="m2-di-", dir=args.work_dir) as temporary:
        work = Path(temporary)
        for case in cases:
            reference = build_reference(case)
            validate_expectation(case, reference)
            source, locations = render_case(case)
            source_path = work / f"{case.name}.tc"
            if case.library:
                lib_path = work / "lib.tc"
                lib_path.write_text(source.replace("#program", "#lib", 1),
                                    encoding="utf-8")
                source_path.write_text("#program\nimport lib\n", encoding="utf-8")
            else:
                source_path.write_text(source, encoding="utf-8")
            cli = check_cli(case, source_path, locations, reference,
                            tc_vm, args.profile, args.timeout)
            telemetry = check_probe(case, source_path, reference, probe,
                                    args.profile, args.timeout, args.require_m2)
            diag_order = None
            if len(reference.dense_diags) > 1 and not case.expect_impl_internal:
                diag_order = check_diag_order(case, source_path, locations,
                                              reference, probe, args.profile,
                                              args.timeout)
            results.append({"name": case.name, "reference_candidates":
                            len(reference.candidates), "reference_diagnostics":
                            len(reference.dense_diags), "cli": cli,
                            "sem_di": telemetry, "diag_order": diag_order})
        multi_unit = check_multi_unit_order(work, probe, args.profile,
                                            args.timeout)
    report = {"schema": "tc-frontend-memory-di-v1", "status": "passed",
              "require_m2": args.require_m2, "profile": args.profile,
              "cases": results, "multi_unit_order": multi_unit}
    if args.output is not None:
        write_report(args.output, report)
    print(json.dumps({"status": "passed", "cases": len(results),
                      "require_m2": args.require_m2,
                      "output": str(args.output) if args.output else None},
                     sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (DiTestError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"frontend-memory DI: {exc}", file=sys.stderr)
        raise SystemExit(1)
