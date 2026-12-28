#!/usr/bin/env python3
"""Independent G16c name-index and local-operation models."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

from frontend_performance_fixtures import generate_fixture

MISSING_SIZE = (1 << 64) - 1
MISSING_U32 = (1 << 32) - 1


class ModelError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ModelError(message)


def sem_name_hash(text: str) -> int:
    value = 1469598103934665603
    for byte in text.encode("ascii"):
        value ^= byte
        value = (value * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return value


class NameIndexModel:
    def __init__(self) -> None:
        self.capacity = 0
        self.slots: list[tuple[str, int] | None] = []
        self.count = 0
        self.inserts = 0
        self.growths = 0
        self.rehashes = 0
        self.zero_slots = 0
        self.copied_bytes = 0
        self.allocations = 0

    def _grow(self) -> None:
        old = self.slots
        self.capacity = 16 if self.capacity == 0 else self.capacity * 2
        self.slots = [None] * self.capacity
        self.growths += 1
        self.rehashes += 1
        self.zero_slots += self.capacity
        self.copied_bytes += sum(slot is not None for slot in old) * 4
        self.allocations += 1
        for slot in old:
            if slot is None:
                continue
            name, value = slot
            index = sem_name_hash(name) & (self.capacity - 1)
            while self.slots[index] is not None:
                index = (index + 1) & (self.capacity - 1)
            self.slots[index] = (name, value)

    def insert(self, name: str, value: int) -> None:
        self.inserts += 1
        if self.capacity == 0 or self.count + 1 > self.capacity - self.capacity // 4:
            self._grow()
        index = sem_name_hash(name) & (self.capacity - 1)
        while self.slots[index] is not None:
            if self.slots[index][0] == name:
                return
            index = (index + 1) & (self.capacity - 1)
        self.slots[index] = (name, value)
        self.count += 1

    def lookup(self, name: str) -> tuple[int | None, int, int]:
        probes = 0
        comparisons = 0
        if self.capacity == 0:
            return None, probes, comparisons
        index = sem_name_hash(name) & (self.capacity - 1)
        while self.slots[index] is not None:
            probes += 1
            comparisons += 1
            if self.slots[index][0] == name:
                return self.slots[index][1], probes, comparisons
            index = (index + 1) & (self.capacity - 1)
        return None, probes, comparisons

    def max_probe_chain(self) -> int:
        maximum = 0
        for slot in self.slots:
            if slot is not None:
                maximum = max(maximum, self.lookup(slot[0])[1])
        maximum = max(maximum, self.lookup("__missing__")[1])
        return maximum


class DirectMapModel:
    def __init__(self, size: int) -> None:
        self.values = [MISSING_SIZE] * size
        self.accesses = 0
        self.boundary_checks = 0
        self.reads = 0

    def get(self, index: int) -> int:
        self.accesses += 1
        self.boundary_checks += 1
        if index < 0 or index >= len(self.values):
            raise ModelError("direct-map index outside frozen key domain")
        self.reads += 1
        return self.values[index]


def _local_name(line: str, keywords: tuple[str, ...]) -> str | None:
    for keyword in keywords:
        if line.startswith(keyword):
            remainder = line[len(keyword):].strip()
            match = re.match(r"[A-Za-z_][A-Za-z0-9_]*", remainder)
            if match:
                return match.group(0)
    return None


def _function_params(line: str) -> str | None:
    match = re.search(r"\bfunc\s+[A-Za-z_][A-Za-z0-9_]*\s*\(", line)
    if match is None:
        return None
    start = match.end()
    depth = 1
    for index in range(start, len(line)):
        if line[index] == "(":
            depth += 1
        elif line[index] == ")":
            depth -= 1
            if depth == 0:
                return line[start:index]
    raise ModelError("unterminated function parameter list")


def parse_local_tables(files: dict[str, bytes]) -> list[list[str]]:
    tables: list[list[str]] = []
    for path in sorted(files):
        text = files[path].decode("utf-8")
        module_kind = None
        blocks: list[str] = []
        current: list[str] | None = None
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if line in {"#program", "#lib"}:
                module_kind = line
                if module_kind == "#program":
                    current = []
                continue
            if line.startswith("struct ") or line.startswith("public struct "):
                blocks.append("struct")
                continue
            if re.search(r"\basm\.(?:aarch64|arm32|riscv32)\b.*\bthen\b", line):
                if "func" in blocks:
                    name = _local_name(line, ("var ", "const "))
                    if name:
                        current.append(name)
                elif module_kind == "#program" and "struct" not in blocks:
                    name = _local_name(line, ("var ",))
                    if name:
                        current.append(name)
                blocks.append("asm")
                continue
            parameters = _function_params(line)
            if parameters is not None:
                current = []
                for parameter in parameters.split(","):
                    parameter_match = re.match(
                        r"(?:@\S+\s+)*([A-Za-z_][A-Za-z0-9_]*)",
                        parameter.strip())
                    name = parameter_match.group(1) if parameter_match else None
                    if name:
                        current.append(name)
                blocks.append("func")
                continue
            if line == "end":
                block = blocks.pop() if blocks else None
                if block == "func":
                    require(current is not None, "function local table is missing")
                    tables.append(current)
                    current = None
                continue
            if line.startswith("unsafe") or line.startswith("asm "):
                blocks.append("other")
                continue
            if blocks:
                if "func" in blocks:
                    name = _local_name(line, ("var ", "const "))
                    if name:
                        current.append(name)
                elif module_kind == "#program" and "struct" not in blocks:
                    name = _local_name(line, ("var ",))
                    if name:
                        current.append(name)
                continue
            if module_kind == "#program":
                name = _local_name(line, ("var ",))
                if name:
                    current.append(name)
        if module_kind == "#program":
            tables.append(current or [])
    return tables


def predict_local_operations(files: dict[str, bytes], lookup_calls: int) -> dict:
    tables = parse_local_tables(files)
    maximum_chain = 0
    table_models = []
    for names in tables:
        model = NameIndexModel()
        for index, name in enumerate(names):
            model.insert(name, index)
        chain = model.max_probe_chain()
        maximum_chain = max(maximum_chain, chain)
        table_models.append({"locals": len(names), "capacity": model.capacity,
                             "max_probe_chain": chain})
    direct = DirectMapModel(max((len(names) for names in tables), default=0))
    if direct.values:
        direct.get(0)
    upper = lookup_calls * (maximum_chain * 2 + 1)
    return {"lookup_calls": lookup_calls, "tables": table_models,
            "max_probe_chain": maximum_chain,
            "probe_comparison_upper": lookup_calls * maximum_chain * 2,
            "direct_access_upper": lookup_calls,
            "total_upper": upper,
            "direct_map": {"accesses": direct.accesses,
                           "boundary_checks": direct.boundary_checks,
                           "reads": direct.reads,
                           "missing": MISSING_SIZE}}


def selftest() -> dict:
    names = []
    index = 0
    while len(names) < 12:
        name = f"n{index}"
        if sem_name_hash(name) & 15 == 0:
            names.append(name)
        index += 1
    model = NameIndexModel()
    for position, name in enumerate(names):
        model.insert(name, position)
    require(model.max_probe_chain() == 12, "forced collision chain was not modeled")
    model.insert(names[0], 99)
    require(model.lookup(names[0])[0] == 0, "duplicate name overwrote first index")
    grown = NameIndexModel()
    for position in range(64):
        grown.insert(f"v{position}", position)
    require(grown.capacity == 128 and grown.growths == 4,
            "name-index growth model drifted")
    direct = DirectMapModel(1)
    require(direct.get(0) == MISSING_SIZE, "direct-map sentinel drifted")
    try:
        direct.get(1)
    except ModelError:
        pass
    else:
        raise ModelError("direct-map out-of-range access was accepted")
    files, _ = generate_fixture("FP-CALL-40")
    prediction = predict_local_operations(files, 1)
    require(prediction["tables"] and prediction["max_probe_chain"] >= 1,
            "local-table parser produced no model")
    nested = {
        "lib.tc": (b"#lib\npublic @safe func f(@align(1) p: int32) void then\n"
                   b"unsafe then\n"
                   b"var x: int32 = copy int32, 1\nend\n"
                   b"var y: int32 = copy int32, 2\n"
                   b"var z: int32 = asm.aarch64 then\nnop\nend\n"
                   b"_ = return\nend\n"),
        "root.tc": b"#program\nimport lib\n",
    }
    require(parse_local_tables(nested) == [["p", "x", "y", "z"], []],
            "nested block parsing corrupted the local table")
    return {"collision_chain": 12, "growth_capacity": grown.capacity,
            "call40_tables": len(prediction["tables"]),
            "call40_max_chain": prediction["max_probe_chain"]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", default="FP-CALL-40")
    parser.add_argument("--lookup-calls", type=int)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.selftest:
            result = selftest()
        else:
            require(args.lookup_calls is not None and args.lookup_calls >= 0,
                    "--lookup-calls must be nonnegative")
            files, _ = generate_fixture(args.fixture)
            result = predict_local_operations(files, args.lookup_calls)
    except (ModelError, OSError, ValueError) as exc:
        print(f"frontend-performance model: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
