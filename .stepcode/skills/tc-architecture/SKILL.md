---
name: tc-architecture
description: >-
  Navigate TC-Compiler source, contracts, diagnostics, tests, and design documents.
  Use for where-is-X questions, call chains, module ownership, diagnostic lookup,
  or authoritative-document routing, including Chinese requests such as 在哪里,
  哪个文件, 调用链, 错误码, 架构, 模块位置. Route to the smallest relevant source
  or document instead of reading the whole repository.
---

# TC-Compiler Architecture

Use this skill for orientation, not as a second source of truth. Start with the
repository rules in [AGENTS.md](../../../AGENTS.md), then open only the document
or source area needed for the question.

## Fast route

| Question | First stop |
| --- | --- |
| What is the current implementation layout? | [src/README.md](../../../src/README.md) |
| What is frozen or implementation-specific? | [src/CONTRACTS.md](../../../src/CONTRACTS.md) |
| What does the language require? | [TC 语言及编译器标准 0.0.54](../../../docs/standards/TC语言及编译器标准-0.0.54.md)（clean-sheet 基线见 0.0.46） |
| What is the target compiler architecture? | [TC 原生编译器设计说明书 0.0.46](../../../docs/designs/TC原生编译器设计说明书-0.0.46.md) |
| How do project files, paths, `tc --init-project`, and `tc --test` work? | [TC 工程模型 0.0.47](../../../docs/designs/TC工程模型-0.0.47.md) |
| How do observation, diagnostics JSON, line maps, and GDB support work? | [TC 开发调试工具链 0.0.47](../../../docs/designs/TC开发调试工具链-0.0.47.md) |
| Which test entry covers a behavior? | [tests/README.md](../../../tests/README.md) |
| Where is a diagnostic code or first-diagnostic rule? | [src/CONTRACTS.md](../../../src/CONTRACTS.md), then `src/diagnostic/` and standard §12 |
| Where is an opcode or frozen IR shape? | `src/ir/instr.h`, `src/ir/operand.h`, `src/ir/block.h`, then standard §6 |
| Where is runtime arithmetic or conversion semantics? | `src/runtime/semantics.c`, `src/runtime/wide.c`, `src/runtime/format.c`, `src/runtime/input.c` |
| Where is VM execution or memory behavior? | `src/vm/interp.c`, `src/vm/memory.c`, `src/vm/vm.h` |
| Where is target code generation? | `src/backend/aarch64/`, `src/backend/arm32/`, `src/backend/riscv32/` |
| Where are CLI, AOT, and project-test policies? | `src/driver/`, `src/project/` |

## Pipeline map

```text
source
  -> frontend/input, num, lex, parse
  -> frontend/module + sem
  -> frontend/ct
  -> frontend/irgen + ir/
  -> vm/ or backend/<target>/
```

Shared infrastructure is in `src/base/`, `src/contract/`, and `src/diagnostic/`.
It is not a language pipeline stage. `src/runtime/` owns the shared semantic core,
formatting, input, profiles, and platform seams.

## Working method

1. Search for the exact symbol or diagnostic before opening documentation.
2. Read the owning module header and implementation together.
3. Use `src/CONTRACTS.md` to distinguish frozen contracts from current implementation conventions.
4. Cross-check behavior against the standard and the narrowest relevant test.
5. Do not infer semantics from historical implementations or old branches.
6. Apply the [implementation-evidence constraint](../../constraints/implementation-evidence.md):
   documentation routes questions, but only real source, executable tests and independent
   probes establish what is implemented.

## Avoid duplicate facts

Test counts, current capabilities, supported profiles, and implementation limits
change independently of this skill. Read them from `README.md`, `src/README.md`,
`src/CONTRACTS.md`, or `tests/README.md` when needed; do not copy them into notes or
new navigation files.
