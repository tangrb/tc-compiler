# Documentation map

This directory keeps the 0.0.46 standard, design, development test plan, the
0.0.47 toolchain and project model, and current gate status.
Chinese: [README.md](README.md).

## Core documents

| Document | Purpose |
| -------- | ------- |
| [TC Language and Compiler Specification 0.0.46](TC语言及编译器标准-0.0.46.md) | Sole authority for syntax, semantics, diagnostics, compiler requirements and platform profiles (§0–§14; 80 codes) |
| [TC Native Compiler Design 0.0.46](TC原生编译器设计说明书-0.0.46.md) | Target architecture: flat TAC IR, semantic runtime, platform profiles, backend and phasing |
| [TC Development Test Plan 0.0.46](TC开发测试计划-0.0.46.md) | S0–S10 stages, gates, code/opcode/chapter coverage and traceability |
| [TC Development and Debugging Toolchain 0.0.47](TC开发调试工具链-0.0.47.md) | 0.0.47 toolchain scope, interface contracts and current capabilities; language semantics remain 0.0.46 |
| [TC Project Model 0.0.47](TC工程模型-0.0.47.md) | 0.0.47 project layout, `tc.project`, `tc` init/test, root anchor and path rules |
| [Gate status](gates/README.en.md) | Current conclusions and evidence entry points |
| [ABI rule matrix](../tests/conformance/abi/README.md) | AAPCS64/AAPCS32/RISC-V ILP32 reference editions, bidirectional C/TC interop, rule coverage and explicit scope limits |

## Current status

- The toolchain version is 0.0.47 and the language/contract version remains 0.0.46/1;
  G0–G11 PASS. There are 100 registered CTests (48 fast), 51 closing checks and a
  0.0.46 coverage matrix of 636/636.
- Current capabilities include three private entry points, the complete project model,
  `tc --init-project`, `tc.project` v1, `tc --test`, canonical/display path separation,
  shared deterministic line maps, VM/AOT observation and source-level debugging,
  diagnostic JSONL, the VM GDB stub, debug ELFs for four profiles, the unified test
  runner and deterministic reduction. Evidence entry points include `t1.observe`,
  `t2.debug`, `t2.gdb`, `gdb_journal.unit`, `gdb_rsp.unit`, `vm.gdb.protocol`
  (451 checks), `vm.gdb.semantics`, `vm.gdb.e2e`, `toolchain.debug_elf`,
  `toolchain.g11_evidence`, `t4.diag`, `toolchain.diag_json`, `toolchain.presets`,
  `toolchain.reduce` and `release.t6_repro`.
- The compiler implements the front end, CT/IR with arena-backed geometric
  instruction-array growth, runtime semantic core, reference VM, full W=64 AArch64,
  W=32 ARM32 and W=32 RISC-V backends/toolchains, checked build,
  ELF/region layout, reset-entry BSS clearing, far-branch long jumps and the
  `aarch64-baremetal`/`arm32-baremetal`/`riscv32-baremetal` platform instances. All 51
  opcodes, all four device policies, 32/64 profile isolation, differential/ABI/
  consistency/artifact/determinism suites, generated ABI fuzz, long-term regression
  and release audit are available.
- Host code uses strict C11 and POSIX 2008. Feature-test macros are local to each
  translation unit, and `realpath` uses X/Open 700. Allowed compiler extensions,
  platform interfaces and portable implementation conventions are in
  [`src/CONTRACTS.md`](../src/CONTRACTS.md#implementation-language-and-host-boundary).
- RTOS, interrupts and concurrency move to 0.0.48. The optional optimization pipeline
  (SSA/regalloc/inlining) is not implemented.
- No C host public library, embedding API or ABI is provided; the only private entry
  points are `tc`/`tc-vm`/`tc-aot`.
- Both 32/64 are targets; `usize`/`isize` are platform-word types (§13.2.1/§13.2.2).

## Repository documents

| Document | Purpose |
| -------- | ------- |
| [README.en.md](../README.en.md) | Project entry, build and current status |
| [CHANGELOG.en.md](../CHANGELOG.en.md) | 0.0.46 implementation and current 0.0.47 delivery status |
| [CONTRIBUTING.en.md](../CONTRIBUTING.en.md) | Contribution workflow |
| [CODE_OF_CONDUCT.en.md](../CODE_OF_CONDUCT.en.md) | Code of conduct |
| [SECURITY.en.md](../SECURITY.en.md) | Security reporting |
| [AGENTS.md](../AGENTS.md) | Agent guide |

Historical implementation and old design documents live only in git tags.
