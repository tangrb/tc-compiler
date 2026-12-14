#!/usr/bin/env python3
"""Load and validate the executable 0.0.50 inline-assembly fixture corpus."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

import inline_asm_fixture_spec as spec
import inline_asm_probe as probe

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FIXTURES = ROOT / "tests/fixtures/inline_asm"
RAW_DIAGNOSTIC_CASES = {
    "TC-ASM-0033", "TC-ASM-0038", "TC-ASM-0040", "TC-ASM-0050",
}
RAW_DIAGNOSTICS = {"TC_CE_ASM_LABEL", "TC_CE_ASM_SYMBOL", "TC_CE_ASM_OPERAND", "TC_CE_SYNTAX"}


class FixtureError(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise FixtureError(message)


def load_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise FixtureError(f"{path}: {exc}") from exc
    require(isinstance(value, dict), f"{path}: expected object")
    return value


def raw_lines(text: str) -> list[str]:
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if re.search(r"\basm\.[A-Za-z_][A-Za-z0-9_]*\b.*\bthen\s*$", line):
            start = index + 1
            break
    require(start is not None, "asm source has no then line")
    end = None
    for index in range(start, len(lines)):
        if re.fullmatch(r"[ \t]*end(?:[ \t]///.*)?[ \t]*", lines[index]):
            end = index
            break
    require(end is not None, "asm source has no end line")
    return lines[start:end]


def materialize_source(case_dir: Path, sub: dict, work_dir: Path) -> Path:
    source = case_dir / sub["source"]
    text = source.read_text(encoding="utf-8")
    if source.name == "crlf.tc":
        text = text.replace("\n", "\r\n")
    elif source.name == "cr.tc":
        text = text.replace("\n", "\r")
    elif source.name == "end_whitespace.tc":
        text = re.sub(r"(?m)^([ \t]*)end[ \t]*$", r"\1end   ", text)
    work_dir.mkdir(parents=True, exist_ok=True)
    target = work_dir / source.name
    target.write_bytes(text.encode("utf-8"))
    return target


def validate_diagnostic_positions(root: Path) -> None:
    positions = load_json(root / "diagnostic_positions.json")
    require(set(positions) == {
        "TC_CE_ASM_TARGET", "TC_CE_ASM_OPERAND", "TC_CE_ASM_CLOBBER",
        "TC_CE_ASM_LABEL", "TC_CE_ASM_SYMBOL", "TC_CE_ASM_VM", "TC_CE_ASM_EFFECT",
    }, "diagnostic position code set")
    for code, sample in positions.items():
        require(set(sample) == {"source", "stage", "line", "column", "token"},
                f"{code}: position fields")
        source = root / sample["source"]
        require(source.is_file(), f"{code}: missing position source")
        lines = source.read_text(encoding="utf-8").splitlines()
        line = sample["line"]
        column = sample["column"]
        require(type(line) is int and type(column) is int and 1 <= line <= len(lines) and column >= 1,
                f"{code}: invalid position")
        require(lines[line - 1][column - 1:column - 1 + len(sample["token"])] == sample["token"],
                f"{code}: position does not point to token")


def validate_asm_source(case_id: str, case_dir: Path, sub: dict, text: str) -> None:
    closure = text
    for module in re.findall(r"(?m)^import[ \t]+([A-Za-z_][A-Za-z0-9_]*)[ \t]*$", text):
        imported = case_dir / f"{module}.tc"
        if imported.is_file():
            closure += "\n" + imported.read_text(encoding="utf-8")
    coverage = {item[6:] for item in sub["assertions"] if item.startswith("cover:")}
    for tag, pattern in spec.SOURCE_COVERAGE_PATTERNS.items():
        if tag in coverage:
            require(re.search(pattern, closure) is not None, f"{sub['id']}: coverage tag {tag} lacks source evidence")
    source_bytes = (case_dir / sub["source"]).read_bytes()
    if coverage & {"asm.crlf", "asm.cr", "end.trailing_whitespace"}:
        with tempfile.TemporaryDirectory(prefix="inline-asm-source-", dir=ROOT / ".tmp") as raw:
            variant_bytes = materialize_source(case_dir, sub, Path(raw)).read_bytes()
            if "asm.crlf" in coverage:
                require(b"\r\n" in variant_bytes and b"\r" not in variant_bytes.replace(b"\r\n", b""),
                        f"{sub['id']}: CRLF materialization failed")
            if "asm.cr" in coverage:
                require(b"\r" in variant_bytes and b"\r\n" not in variant_bytes,
                        f"{sub['id']}: CR materialization failed")
            if "end.trailing_whitespace" in coverage:
                require(re.search(rb"(?m)^[ \t]*end[ \t]{3}\r?$", variant_bytes) is not None,
                        f"{sub['id']}: trailing-whitespace materialization failed")
    if "lexer.nul" in coverage:
        require(b"\0" in source_bytes, f"{sub['id']}: NUL coverage lacks NUL byte")
    if "lexer.non_ascii" in coverage:
        require(any(byte >= 0x80 for byte in source_bytes), f"{sub['id']}: non-ASCII coverage lacks non-ASCII byte")
    positive = sub["diagnostic"] is None and sub["exit_code"] == 0
    if positive and sub["execution_mode"] == "aot":
        require(text.lstrip().startswith("#program"), f"{sub['id']}: successful AOT root must be #program")
        require(not re.search(r"(?m)^[ \t]*end[ \t]+//(?!/)", text), f"{sub['id']}: TC comments must use ///")
        if "writeln" in text:
            require(bool(sub["stdout"]), f"{sub['id']}: writeln fixture requires non-empty stdout")
        for module in re.findall(r"(?m)^import[ \t]+([A-Za-z_][A-Za-z0-9_]*)[ \t]*$", text):
            require((case_dir / f"{module}.tc").is_file(), f"{sub['id']}: missing imported fixture {module}.tc")
        for name in sub["asm_external_symbols"]:
            stub = case_dir / f"{name}.S"
            require(stub.is_file(), f"{sub['id']}: missing external symbol stub {stub.name}")
            stub_text = stub.read_text(encoding="utf-8")
            require(f".globl {name}" in stub_text and re.search(r"(?m)^[ \t]*ret[ \t]*$", stub_text),
                    f"{sub['id']}: invalid external symbol stub {stub.name}")
    if case_id == "TC-ASM-0006":
        require("5: imm" in text and "%2" in text, f"{sub['id']}: immediate operand is not exercised")
    if positive and sub["diagnostic"] != "TC_CE_MISSING_END":
        body = "\n".join(raw_lines(closure))
        label_lines = {match.group(1): match.start() for match in
                       re.finditer(r"(?m)^[ \t]*@@([A-Za-z_][A-Za-z0-9_]*):[ \t]*$", body)}
        conditional = re.search(r"(?m)^[ \t]*(?:b\.|bne|beq|blt|bge|ble|bgt|cbz|cbnz|tbz|tbnz)", body)
        for match in re.finditer(r"(?m)^[ \t]*b[ \t]+@@([A-Za-z_][A-Za-z0-9_]*)[ \t]*$", body):
            target = match.group(1)
            require(not (target in label_lines and label_lines[target] < match.start() and conditional is None),
                    f"{sub['id']}: unconditional managed-label self-loop cannot exit normally")


def validate_intrinsic_descriptor(sub: dict, descriptor: dict) -> None:
    require(set(descriptor) == {"schema", "fixture_kind", "ir", "expected"},
            f"{sub['id']}: intrinsic descriptor fields")
    require(descriptor["schema"] == 2 and descriptor["fixture_kind"] == "intrinsic-ir",
            f"{sub['id']}: intrinsic descriptor schema")
    ir = descriptor["ir"]
    require(isinstance(ir, dict) and set(ir) == {
        "opcode", "intrinsic_id", "name", "params", "result", "terminator",
        "effects", "traps", "status",
    }, f"{sub['id']}: intrinsic IR fields")
    require(ir["opcode"] == "TC_INTRINSIC", f"{sub['id']}: intrinsic opcode")
    entry = spec.INTRINSIC_REGISTRY.get(ir["intrinsic_id"])
    require(entry is not None, f"{sub['id']}: unknown intrinsic id")
    require(ir["name"] == entry["name"] and ir["result"] == entry["result"] and
            ir["terminator"] is entry["terminator"] and ir["status"] == entry["status"] and
            tuple(ir["effects"]) == entry["effects"] and tuple(ir["traps"]) == entry["traps"],
            f"{sub['id']}: intrinsic registry drift")
    require(isinstance(ir["params"], list) and
            [param.get("type") for param in ir["params"]] == list(entry["params"]),
            f"{sub['id']}: intrinsic parameter types")
    for param in ir["params"]:
        expected_fields = {"kind", "type", "value"}
        if param.get("type") == "ptr<uint8>":
            expected_fields.add("name")
        require(set(param) == expected_fields and param["kind"] == "imm",
                f"{sub['id']}: intrinsic parameter shape")
        if param["type"] == "ptr<uint8>":
            require(isinstance(param.get("name"), str) and param["name"] != "",
                    f"{sub['id']}: intrinsic file name")
    require(isinstance(descriptor["expected"], dict), f"{sub['id']}: intrinsic expectation")
    expected = descriptor["expected"]
    if entry["name"].startswith("TC_INTR_RT_IO_READ_"):
        require(expected.get("result") == "uint64", f"{sub['id']}: read result expectation")
    elif entry["name"].startswith("TC_INTR_RT_IO_WRITE_"):
        require(expected.get("result") == "void" and expected.get("all_or_nothing") is True and
                expected.get("terminator") is False, f"{sub['id']}: write expectation")
    elif entry["name"] == "TC_INTR_RT_PLATFORM_EXIT":
        require(expected.get("terminator") is True and expected.get("exit_code") == 0,
                f"{sub['id']}: platform exit expectation")
    elif entry["name"] == "TC_INTR_RT_PLATFORM_TRAP":
        require(expected.get("terminator") is True and
                isinstance(expected.get("trap"), str) and expected["trap"].startswith("TC_RE_"),
                f"{sub['id']}: platform trap expectation")
    if entry["status"] == "reserved":
        require(sub["exit_code"] == 71 and descriptor["expected"].get("emission") == "forbidden",
                f"{sub['id']}: reserved intrinsic must fail closed")


def validate_asm_ir_descriptor(case_id: str, sub: dict, descriptor: dict) -> None:
    require(set(descriptor) == {"schema", "fixture_kind", "selector", "ir", "expected"},
            f"{sub['id']}: asm IR descriptor fields")
    require(descriptor["schema"] == 2 and descriptor["fixture_kind"] == "asm-ir" and
            descriptor["selector"] == sub["selector"], f"{sub['id']}: asm IR descriptor schema")
    ir = descriptor["ir"]
    require(isinstance(ir, dict) and set(ir) == {
        "opcode", "result", "terminator", "raw_body", "operands", "clobbers",
        "labels", "line_spans", "aux",
    }, f"{sub['id']}: asm IR fields")
    require(ir["opcode"] == "TC_ASM" and ir["result"] is None and ir["terminator"] is False,
            f"{sub['id']}: asm IR result/terminator")
    require(isinstance(ir["raw_body"], str), f"{sub['id']}: raw body")
    require(isinstance(ir["operands"], list) and ir["operands"], f"{sub['id']}: operands")
    for index, operand in enumerate(ir["operands"]):
        require(set(operand) == {"index", "kind", "class", "type", "object", "src", "union_value"} and
                operand["index"] == index and operand["kind"] in {"out", "inout", "in"} and
                operand["class"] in {"reg", "imm"} and isinstance(operand["type"], str) and
                isinstance(operand["object"], str) and operand["object"] and
                isinstance(operand["union_value"], int), f"{sub['id']}: operand shape")
    require(isinstance(ir["clobbers"], list) and isinstance(ir["labels"], list) and
            isinstance(ir["line_spans"], list) and ir["line_spans"], f"{sub['id']}: asm IR arrays")
    for span in ir["line_spans"]:
        require(set(span) == {"line", "start", "end"} and type(span["line"]) is int and
                type(span["start"]) is int and type(span["end"]) is int and
                0 <= span["start"] <= span["end"] <= len(ir["raw_body"]), f"{sub['id']}: line span")
    aux = ir["aux"]
    require(isinstance(aux, dict) and set(aux) == {
        "kind", "operand_count", "clobber_count", "label_count", "line_span_count", "arena_owned",
    } and aux["kind"] == "asm" and aux["arena_owned"] is True and aux["operand_count"] == len(ir["operands"]) and
        aux["clobber_count"] == len(ir["clobbers"]) and aux["label_count"] == len(ir["labels"]) and
        aux["line_span_count"] == len(ir["line_spans"]), f"{sub['id']}: asm aux counts")
    require(isinstance(descriptor["expected"], dict), f"{sub['id']}: asm IR expectation")
    if case_id == "TC-ASM-0034":
        objects = [operand["object"] for operand in ir["operands"]]
        require(any(first == second or first.startswith(second + ".") or second.startswith(first + ".")
                    for index, first in enumerate(objects) for second in objects[index + 1:]),
                f"{sub['id']}: output overlap is not represented")
    if case_id == "TC-ASM-0049":
        expected = descriptor["expected"]
        require(ir["operands"][0]["src"] == "TC_OP_DISCARD" and
                ir["operands"][0]["union_value"] == 0 and
                expected.get("has_result") is False and expected.get("terminator") is False and
                expected.get("pure_output_src") == "TC_OP_DISCARD" and
                expected.get("union_value") == 0 and
                expected.get("padding_excluded_from_comparison") is True and
                expected.get("frozen_readonly") is True and expected.get("arena_owned") is True,
                f"{sub['id']}: pure output/IR normalization")


def validate_toolchain_descriptor(sub: dict, descriptor: dict) -> None:
    require(set(descriptor) == {"schema", "fixture_kind", "selector", "mutation", "expected_exit"},
            f"{sub['id']}: toolchain descriptor fields")
    require(descriptor["schema"] == 2 and descriptor["fixture_kind"] == "toolchain" and
            descriptor["selector"] == sub["selector"], f"{sub['id']}: toolchain descriptor schema")
    mutation = descriptor["mutation"]
    require(isinstance(mutation, dict), f"{sub['id']}: toolchain mutation")
    kind = mutation.get("kind")
    if kind == "raw-symbol-definition":
        require(set(mutation) == {"kind", "symbol", "bind"} and mutation["bind"] == "global" and
                isinstance(mutation["symbol"], str) and mutation["symbol"], f"{sub['id']}: symbol mutation")
    elif kind == "raw-weak-definition":
        require(set(mutation) == {"kind", "symbol", "bind"} and mutation["bind"] == "weak" and
                isinstance(mutation["symbol"], str) and mutation["symbol"], f"{sub['id']}: weak mutation")
    elif kind == "raw-section-reference":
        require(set(mutation) == {"kind", "section"} and mutation["section"] == ".text",
                f"{sub['id']}: section mutation")
    elif kind == "raw-global-und-dollar-d":
        require(set(mutation) == {"kind", "symbol"} and mutation["symbol"] == "$d",
                f"{sub['id']}: GLOBAL UND $d mutation")
    elif kind == "local-mapping-symbol":
        require(set(mutation) == {"kind", "symbol"} and mutation["symbol"] == "$d",
                f"{sub['id']}: LOCAL mapping mutation")
    elif kind == "literal-pool":
        require(set(mutation) == {"kind", "value"} and mutation["value"] == "0x12345678",
                f"{sub['id']}: literal pool mutation")
    elif kind == "relaxation-relocation":
        require(set(mutation) == {"kind", "symbol"} and mutation["symbol"] == "_start",
                f"{sub['id']}: relaxation mutation")
    else:
        raise FixtureError(f"{sub['id']}: unknown toolchain mutation")
    require(descriptor["expected_exit"] == sub["exit_code"] and
            sub["exit_code"] in ({70} if kind in {
                "raw-symbol-definition", "raw-weak-definition", "raw-section-reference",
                "raw-global-und-dollar-d",
            } else {0}), f"{sub['id']}: toolchain exit mismatch")


def validate_subcase(case_id: str, case_dir: Path, sub: dict) -> dict:
    require(set(sub) == {
        "id", "source", "source_kind", "fixture_kind", "execution_mode", "profiles",
        "selector", "expect_target_mismatch", "build_modes", "checked", "debug",
        "optimization_levels", "stdin", "stdout", "exit_code", "trap", "diagnostic",
        "assertions", "expectation_source", "contract_ids", "test_ids", "asm_external_symbols",
    }, f"{case_id}: subcase fields")
    source = case_dir / sub["source"]
    require(source.is_file(), f"{sub['id']}: missing source {source}")
    require(source.resolve().is_relative_to(case_dir.resolve()), f"{sub['id']}: source escapes case")
    require(sub["source_kind"] == source.suffix.lstrip("."), f"{sub['id']}: source kind mismatch")
    require(sub["fixture_kind"] in {"asm-source", "intrinsic-ir", "asm-ir", "toolchain"},
            f"{sub['id']}: fixture kind")
    require(sub["execution_mode"] in {"aot", "vm", "ir"}, f"{sub['id']}: execution mode")
    require(set(sub["contract_ids"]) == set(spec.CASE_CONTRACTS[case_id]), f"{sub['id']}: contracts")
    require(set(sub["test_ids"]) == set(spec.tests_for(case_id)), f"{sub['id']}: tests")
    coverage = {item[6:] for item in sub["assertions"] if item.startswith("cover:")}
    require(coverage <= spec.REQUIRED_COVERAGE, f"{sub['id']}: unknown coverage tags {sorted(coverage - spec.REQUIRED_COVERAGE)}")
    text = source.read_text(encoding="utf-8")
    if sub["fixture_kind"] == "asm-source":
        validate_asm_source(case_id, case_dir, sub, text)
        require(sub["source_kind"] == "tc" and sub["selector"] is not None,
                f"{sub['id']}: asm source requires selector")
        selector_text = text
        if f"asm.{sub['selector']}" not in selector_text:
            for module in re.findall(r"(?m)^import[ \t]+([A-Za-z_][A-Za-z0-9_]*)[ \t]*$", text):
                imported = case_dir / f"{module}.tc"
                if imported.is_file():
                    selector_text += "\n" + imported.read_text(encoding="utf-8")
        require(f"asm.{sub['selector']}" in selector_text, f"{sub['id']}: selector absent from source closure")
        if sub["execution_mode"] == "aot":
            if sub["expect_target_mismatch"]:
                require(sub["diagnostic"] == "TC_CE_ASM_TARGET", f"{sub['id']}: mismatch diagnostic")
                require(sub["selector"] == "unknown" or
                        all(profile not in spec.COMPATIBLE_PROFILES[sub["selector"]]
                            for profile in sub["profiles"]), f"{sub['id']}: compatible mismatch")
            else:
                require(all(profile in spec.COMPATIBLE_PROFILES[sub["selector"]]
                            for profile in sub["profiles"]), f"{sub['id']}: profile mismatch")
        else:
            require(set(sub["profiles"]) <= set(spec.VM_PROFILES), f"{sub['id']}: VM profiles")
        if sub["diagnostic"] != "TC_CE_MISSING_END":
            lines = raw_lines(selector_text)
            if case_id in RAW_DIAGNOSTIC_CASES and sub["diagnostic"] in RAW_DIAGNOSTICS:
                observed = {probe.raw_lexical_sample(line) for line in lines}
                require(sub["diagnostic"] in observed,
                        f"{sub['id']}: expected raw diagnostic not present: {observed}")
        for name in sub["asm_external_symbols"]:
            require(name in text, f"{sub['id']}: external symbol {name} absent from source")
    elif sub["fixture_kind"] == "intrinsic-ir":
        require(sub["source_kind"] == "json" and sub["selector"] is None,
                f"{sub['id']}: intrinsic source metadata")
        descriptor = load_json(source)
        validate_intrinsic_descriptor(sub, descriptor)
        require(not sub["asm_external_symbols"], f"{sub['id']}: intrinsic external symbols")
    elif sub["fixture_kind"] == "asm-ir":
        require(sub["source_kind"] == "json" and sub["selector"] in spec.SELECTORS and
                sub["execution_mode"] == "ir", f"{sub['id']}: asm IR metadata")
        require(all(profile in spec.COMPATIBLE_PROFILES[sub["selector"]]
                    for profile in sub["profiles"]), f"{sub['id']}: asm IR profile mismatch")
        descriptor = load_json(source)
        validate_asm_ir_descriptor(case_id, sub, descriptor)
        require(not sub["asm_external_symbols"], f"{sub['id']}: asm IR external symbols")
    else:
        require(sub["source_kind"] == "json" and sub["selector"] in spec.SELECTORS and
                sub["execution_mode"] == "aot", f"{sub['id']}: toolchain metadata")
        require(all(profile in spec.COMPATIBLE_PROFILES[sub["selector"]]
                    for profile in sub["profiles"]), f"{sub['id']}: toolchain profile mismatch")
        descriptor = load_json(source)
        validate_toolchain_descriptor(sub, descriptor)
        require(not sub["asm_external_symbols"], f"{sub['id']}: toolchain external symbols")
    return {"id": sub["id"], "fixture_kind": sub["fixture_kind"],
            "execution_mode": sub["execution_mode"], "source": sub["source"]}


def validate_corpus(root: Path = DEFAULT_FIXTURES, *, require_coverage: bool = False) -> dict:
    validate_diagnostic_positions(root)
    sidecars = sorted(root.glob("*/case.json"))
    require(len(sidecars) == 50, f"expected 50 case sidecars, found {len(sidecars)}")
    seen_cases = set()
    seen_sources = set()
    covered: set[str] = set()
    subcase_count = 0
    for sidecar_path in sidecars:
        sidecar = load_json(sidecar_path)
        require(set(sidecar) == {"case_id", "directory", "expectation", "subcases"},
                f"{sidecar_path}: sidecar fields")
        case_id = sidecar["case_id"]
        require(case_id in spec.CASE_CONTRACTS and case_id not in seen_cases,
                f"{sidecar_path}: case id")
        seen_cases.add(case_id)
        case_dir = sidecar_path.parent
        require(sidecar["directory"].rstrip("/") == case_dir.name, f"{case_id}: directory mismatch")
        require(isinstance(sidecar["subcases"], list) and sidecar["subcases"],
                f"{case_id}: no subcases")
        for index, sub in enumerate(sidecar["subcases"], 1):
            require(sub.get("id") == f"{case_id}.{index:02d}", f"{case_id}: subcase id/order")
            source = (case_dir / sub["source"]).resolve()
            require(source not in seen_sources, f"{case_id}: duplicate source {source}")
            seen_sources.add(source)
            validate_subcase(case_id, case_dir, sub)
            covered.update(item[6:] for item in sub["assertions"] if item.startswith("cover:"))
            subcase_count += 1
    require(seen_cases == set(spec.CASE_CONTRACTS), "fixture case coverage mismatch")
    if require_coverage:
        missing = spec.REQUIRED_COVERAGE - covered
        require(missing <= spec.PROBE_REQUIRED_COVERAGE,
                f"fixture coverage lacks non-probe requirements: {sorted(missing - spec.PROBE_REQUIRED_COVERAGE)}")
    return {"cases": len(seen_cases), "subcases": subcase_count,
            "sources": len(seen_sources), "coverage": sorted(covered), "result": "PASS"}


def selftest() -> dict:
    summary = validate_corpus(require_coverage=True)
    with tempfile.TemporaryDirectory(prefix="inline-asm-fixtures-", dir=ROOT / ".tmp") as raw:
        def reject(label: str, mutate) -> None:
            candidate = Path(raw) / label
            shutil.copytree(DEFAULT_FIXTURES, candidate)
            mutate(candidate)
            try:
                validate_corpus(candidate, require_coverage=True)
            except FixtureError:
                return
            raise FixtureError(f"selftest accepted {label}")

        def missing_source(root: Path) -> None:
            (root / "aarch64_basic" / "main.tc").unlink()

        def corrupt_sidecar(root: Path) -> None:
            (root / "arm32_basic" / "case.json").write_text("{", encoding="utf-8")

        def wrong_selector(root: Path) -> None:
            path = root / "riscv32_basic" / "main.tc"
            path.write_text(path.read_text(encoding="utf-8").replace("asm.riscv32", "asm.aarch64"),
                            encoding="utf-8")

        def bad_intrinsic(root: Path) -> None:
            path = root / "heap_intrinsic_reserved" / "main.json"
            descriptor = load_json(path)
            descriptor["intrinsic_id"] = "TC_INTR_RT_UNKNOWN"
            path.write_text(json.dumps(descriptor), encoding="utf-8")

        def bad_stdout(root: Path) -> None:
            path = root / "aarch64_basic" / "case.json"
            sidecar = load_json(path)
            sidecar["subcases"][0]["stdout"] = ""
            path.write_text(json.dumps(sidecar), encoding="utf-8")

        def bad_position(root: Path) -> None:
            path = root / "diagnostic_positions.json"
            positions = load_json(path)
            positions["TC_CE_ASM_TARGET"]["line"] = 3
            path.write_text(json.dumps(positions), encoding="utf-8")

        def missing_stub(root: Path) -> None:
            (root / "external_symbol_root" / "asm_test_root.S").unlink()

        def self_loop(root: Path) -> None:
            path = root / "managed_labels" / "main.tc"
            path.write_text(path.read_text(encoding="utf-8").replace(
                "        b @@done\n        @@middle:\n        nop\n        @@done:\n        add %0, %1, #1",
                "        @@loop:\n        add %0, %1, #1\n        b @@loop"), encoding="utf-8")

        def bad_toolchain(root: Path) -> None:
            path = root / "global_symbol_definition" / "main.json"
            descriptor = load_json(path)
            descriptor["mutation"]["kind"] = "unknown-mutation"
            path.write_text(json.dumps(descriptor), encoding="utf-8")

        def missing_coverage(root: Path) -> None:
            path = root / "aarch64_basic" / "case.json"
            sidecar = load_json(path)
            sidecar["subcases"][0]["assertions"] = [
                item for item in sidecar["subcases"][0]["assertions"] if not item.startswith("cover:")]
            path.write_text(json.dumps(sidecar), encoding="utf-8")

        mutations = (
            ("missing-source", missing_source),
            ("corrupt-sidecar", corrupt_sidecar),
            ("selector-drift", wrong_selector),
            ("intrinsic-drift", bad_intrinsic),
            ("stdout-drift", bad_stdout),
            ("diagnostic-position-drift", bad_position),
            ("missing-external-stub", missing_stub),
            ("managed-label-self-loop", self_loop),
            ("toolchain-descriptor-drift", bad_toolchain),
            ("coverage-drift", missing_coverage),
        )
        for label, mutate in mutations:
            reject(label, mutate)
    return {**summary, "negative_cases": len(mutations)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--selftest", action="store_true")
    parser.add_argument("--fixtures", type=Path, default=DEFAULT_FIXTURES)
    args = parser.parse_args(argv)
    try:
        result = selftest() if args.selftest else validate_corpus(args.fixtures)
    except (FixtureError, OSError, KeyError, TypeError) as exc:
        print(f"inline-asm fixtures: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
