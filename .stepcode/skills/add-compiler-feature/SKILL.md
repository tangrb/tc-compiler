---
name: add-compiler-feature
description: >-
  Implement or extend TC language, compiler, runtime, VM, backend, CLI, project,
  or debugging behavior. Use for new syntax, operators, opcodes, types, conversion
  rules, target features, project features, or toolchain capabilities, including
  Chinese requests such as 新增特性, 支持某语法, 添加运算符, 实现后端能力, 扩展编译器.
  Route the change through the authoritative standard, design, owning modules,
  and matching tests.
---

# Add a TC-Compiler Feature

Read [AGENTS.md](../../../AGENTS.md) first. Language semantics and diagnostics are
owned by [TC 语言及编译器标准 0.0.54](../../../docs/standards/TC语言及编译器标准-0.0.54.md);
architecture is owned by [TC 原生编译器设计说明书 0.0.46](../../../docs/designs/TC原生编译器设计说明书-0.0.46.md).
Toolchain and project behavior additionally follow
[TC 开发调试工具链 0.0.47](../../../docs/designs/TC开发调试工具链-0.0.47.md) and
[TC 工程模型 0.0.47](../../../docs/designs/TC工程模型-0.0.47.md).

For long implementation tasks, also apply the
[token-efficiency constraint](../../constraints/token-efficiency.md): do not poll
background jobs, batch related probes, bound tool output, and checkpoint at
phase boundaries.

## 1. Classify the change

| Change | Owning area | Required checks |
| --- | --- | --- |
| Lexing, syntax, parse IR | `src/frontend/input.c`, `num.c`, `lex.c`, `parse.c` | Standard §2/§15; frontend and static conformance tests |
| Modules, names, types, layout, conversions | `src/frontend/module.c`, `sem*.c`, `src/ir/type.*`, `structs.h` | Standard §3–§5/§14; SEM/IR tests; W32 and W64 |
| CFG, definite initialization, returns, calls, safety, annotations | `src/frontend/sem*.c` | Standard §5/§9/§10/§13; SEM and diagnostic-order tests |
| Compile-time evaluation | `src/frontend/ct.c`, `src/runtime/semantics.c` | Standard §3.10/§4.10/§6; CT tests and static cases |
| Final IR or printing | `src/frontend/irgen*.c`, `src/ir/` | Frozen contracts in `src/CONTRACTS.md`; IR tests |
| Runtime arithmetic, formatting, input, traps | `src/runtime/`, `src/vm/` | Standard §6/§12/§13; VM tests and golden/runtime cases |
| AArch64, ARM32, or RISC-V lowering | `src/backend/<target>/` | Design §9–§11; ABI, differential, platform, and determinism tests |
| CLI, observation, diagnostics JSON, AOT artifacts | `src/driver/` | Toolchain design; CLI, observation, artifact, and output-safety tests |
| Project model, initialization, project test runner | `src/project/`, `src/driver/test_runner*.c` | Project model design; project and filesystem-identity tests |
| Line maps, DWARF, GDB | `src/ir/linemap.*`, `src/vm/gdb*.c`, `src/driver/aot_*.c` | Toolchain design; debug ELF, GDB, and reproducibility tests |

If the change alters a frozen opcode set, diagnostic set, ABI contract, public
surface, or language version, stop and identify the required standards change.
Do not hide a contract change inside an implementation patch.

## 2. Establish the smallest reproduction

Before writing code, fixtures, manifests or gates, apply the project's
[implementation-evidence constraint](../../constraints/implementation-evidence.md).
Documents define obligations; they are not evidence that an implementation exists.
Do not infer source layout, fixture content, contract mappings or runtime behavior
from table shape, field names or matching numeric IDs.

- Identify the real artifact, its consumer, the failure path and the independent
  observation that will prove the behavior.
- Add or identify a test that fails for the missing behavior.
- Derive expected output from the standard or an explicit design rule, not from
  the current compiler output.
- For target-dependent behavior, state the profile and word size.
- For I/O, output-path, manifest, or debugger behavior, include identity and
  failure-path cases where relevant.

## 3. Implement through the owning layer

Follow the pipeline in `src/README.md`:

```text
frontend -> IR -> runtime/VM -> backend -> driver/project -> tests/docs
```

Rules:

- Keep target-independent semantics in `frontend/`, `ir/`, `runtime/`, and `vm/`.
- Keep target lowering and platform policy in `backend/<target>/`.
- Reuse `runtime/semantics.c` for arithmetic and conversions; do not create a
  second implementation for CT, VM, or one backend.
- Preserve the frozen `TcBlock` layout and frozen operand/instruction shapes.
- Keep the diagnostic set closed at the count defined by the target standard.
  Implementation failures use the private implementation-error mapping, not language diagnostics.
- Preserve strict C11/POSIX 2008 boundaries and the private `tc_core`-only build.
- Do not reintroduce a C host public library, embedding API, or AOT embed mode.
- Follow the token-efficiency constraint for command batching, background jobs,
  output bounds and context checkpoints.
- Keep new C/H files within the `toolchain.source_size` budget; split by
  responsibility before crossing the hard threshold.
- Treat 32-bit and 64-bit profiles explicitly for `usize`/`isize`, `sizeof`,
  `bitcast`, `trunc`, layout, constants, and diagnostics.

## 4. Add coverage at the right level

| Behavior | Typical coverage |
| --- | --- |
| Token, parse, type, CT, IR invariant | `tests/unit/` plus static conformance cases |
| Observable runtime semantics | `tests/conformance/runtime/`, golden tests, VM unit tests |
| VM/AOT parity | `tests/conformance/diff/` and consistency tests |
| ABI or aggregate passing | `tests/conformance/abi/` |
| Bare-metal device or startup behavior | `tests/conformance/platform/` |
| Checked-build or mandatory trap separation | `tests/conformance/checked/` |
| CLI, artifacts, output identity, debug info | `tests/tools/`, `tests/project/`, determinism tests |
| Security or fail-closed boundary | `tests/adversarial/` |

For every implementation, explicitly assess adversarial coverage. Add or update a
focused negative case for semantic, runtime, backend, toolchain, filesystem-identity
or release-gate changes; do not mark those areas N/A. Register new CTest entries in
`tests/CMakeLists.txt`. Keep generated fixtures and
build products under `.tmp/`; version-controlled test sources remain under
`tests/`.

## 5. Update documentation minimally

- Change the standard only when language semantics, diagnostics, or platform
  contracts change.
- Change the design when architecture or module ownership changes.
- Update `src/CONTRACTS.md` for current implementation conventions and limits.
- Update `README.md`, `src/README.md`, or `tests/README.md` only for current
  capabilities, commands, or test entry points.
- Do not copy capability lists or test counts into skills.

## 6. Validate

Start with the narrowest relevant CTest or script, then run:

```sh
cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang
cmake --build .tmp/build
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --shard-count 4 --all-shards --mode single \
  --test-jobs 4 --resume
python3 tests/closeout.py --build-dir .tmp/build
```

Use the `run-tests` skill for focused commands. Before declaring the change
complete, run the full adversarial suite and perform a `review-tc-code` self-review
of the diff; fix findings or document an explicit blocker.
