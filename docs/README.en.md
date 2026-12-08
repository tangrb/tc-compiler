# Documentation map

This directory keeps the 0.0.46 standard, design, development test plan, the
0.0.47 toolchain and project model, the 0.0.48–0.0.56 development goal plan,
the 0.0.48 development test plan and runtime modularization design, the 0.0.49
backend efficiency design and development test plan, and current gate status.
Chinese: [README.md](README.md).

## Core documents

| Document | Purpose |
| -------- | ------- |
| [TC Language and Compiler Specification 0.0.46](TC语言及编译器标准-0.0.46.md) | Sole authority for syntax, semantics, diagnostics, compiler requirements and platform profiles (§0–§14; 80 codes) |
| [TC Native Compiler Design 0.0.46](TC原生编译器设计说明书-0.0.46.md) | Target architecture: flat TAC IR, semantic runtime, platform profiles, backend and phasing |
| [TC Development Test Plan 0.0.46](TC开发测试计划-0.0.46.md) | S0–S10 stages, gates, code/opcode/chapter coverage and traceability |
| [TC Development and Debugging Toolchain 0.0.47](TC开发调试工具链-0.0.47.md) | 0.0.47 toolchain scope, interface contracts and current capabilities; language semantics remain 0.0.46 |
| [TC Project Model 0.0.47](TC工程模型-0.0.47.md) | 0.0.47 project layout, `tc.project`, `tc` init/test, root anchor and path rules |
| [TC Development Goal Plan 0.0.48–0.0.56](TC开发目标规划-0.0.48-0.0.56.md) | Version goals, milestones, dependencies, risks and acceptance gates |
| [TC Development Test Plan 0.0.48](TC开发计划-0.0.48.md) | Scope, quality goals, test system, stages and G12 gate for 0.0.48 |
| [TC Runtime Modularization Design 0.0.48](TC运行时模块化设计-0.0.48.md) | Detailed design: modules, private APIs, build/link, arenas and error model |
| [TC Backend Efficiency Design 0.0.49](TC后端执行效率设计-0.0.49.md) | Detailed design: access facts, frames/calls, floating point, reports and backend capabilities |
| [TC Development Test Plan 0.0.49](TC开发计划-0.0.49.md) | M0a–M4, performance criteria, test system and G13 gate for 0.0.49 |
| [M0 baseline record](gates/TC-M0基线记录-0.0.48.md) | Current four-profile B0, fixed-fixture and dual-arena prototype evidence |
| [M1 link-layout record](gates/TC-M1链接布局记录-0.0.48.md) | Four-profile B1, 4 KiB/GC/root evidence and M1 adversarial coverage |
| [M2 runtime-module record](gates/TC-M2运行时模块记录-0.0.48.md) | Modules, helpers, sections, function/descriptor GC and M2 adversarial evidence |
| [M3 runtime-buffer record](gates/TC-M3运行时缓冲记录-0.0.48.md) | `D+1` frames, dual arenas, bounded input/decimal buffers and M3 adversarial evidence |
| [M4 integration record](gates/TC-M4集成对抗记录-0.0.48.md) | Four-profile regression, S11 artifact/determinism, allocator alignment and maximum-token gates |
| [G12 gate record](gates/TC-G12门禁报告-0.0.48.md) | 0.0.48 gate conclusion, release evidence and current limits |
| [M0a evidence record](gates/TC-M0a前置证据记录-0.0.49.md) | 0.0.49 fixture/report/FP/performance-protocol evidence and current limits |
| [M0b baseline record](gates/TC-M0b实施基线记录-0.0.49.md) | 0.0.49 host interfaces, fixture validation, four-profile B0 and current limits |
| [M1 field/copy record](gates/TC-M1字段复制记录-0.0.49.md) | 0.0.49 four-profile field/copy fast paths, B1 and adversarial evidence |
| [M2 frame/call record](gates/TC-M2帧调用记录-0.0.49.md) | 0.0.49 inline frame table, call fast paths, B2 and adversarial evidence |
| [M3 floating-point record](gates/TC-M3浮点记录-0.0.49.md) | 0.0.49 three-backend FP fast paths, FP state, B3 and adversarial evidence |
| [G13 gate record](gates/TC-G13门禁报告-0.0.49.md) | 0.0.49 M0a–M4/G13 conclusion, Bf, full validation and current limits |
| [TC release process](TC发布流程.md) | Candidate commit, signed evidence, master fast-forward, tag, automatic Release, artifact verification and gate closure |
| [Adversarial review evidence schema](gates/schemas/adversarial-review-evidence.schema.json) | Commit, toolchain, results, artifact digests and findings structure; collector is `tests/tools/review_evidence_collect.py` |
| [0.0.49 documentation-site source binding](site/backend-efficiency-sources.json) | SHA-256 binding between the online design documents and authoritative repository Markdown |
| [Gate status](gates/README.en.md) | Current gate conclusions, pending gates and evidence entry points |
| [ABI rule matrix](../tests/conformance/abi/README.md) | AAPCS64/AAPCS32/RISC-V ILP32 reference editions, bidirectional C/TC interop, rule coverage and explicit scope limits |
| [Implementation layout](../src/README.md) | Source directories, module ownership and target-neutral/target-specific boundaries |
| [Frozen contracts and implementation conventions](../src/CONTRACTS.md) | Diagnostics, IR, runtime, paths, output, debugging and development-measurement conventions |
| [Testing guide](../tests/README.md) | CTest entry points, labels, evidence, determinism shards and performance baselines |
| [Adversarial testing and review plan](对抗性测试与审查方案.md) | Independent oracles, mutation tests, filesystem identity, review-evidence integrity, root permission-negative tests, release gates and current limits |

## Current status

Current capabilities, verification scope and limits are maintained in
[README.en.md](../README.en.md). Test and evidence entry points are in
[tests/README.md](../tests/README.md), and gate conclusions are in
[gate status](gates/README.md). This page is navigation only and does not
duplicate capability lists or test counts.

Evidence quick index: RISC-V/`riscv32` platform coverage is in the S10 suites;
source-level debugging is in `t2.debug`/`t2.gdb`; VM protocol regressions are in
`vm.gdb.protocol`. Full entry points and reproduction commands live in the tests README.

- Current toolchain 0.0.49 keeps language/contract 0.0.46/1; G0–G13 PASS, 0.0.49 is not yet released, and [v0.0.48](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.48) is released. See the [TC release process](TC发布流程.md).
- CMake writes a build-tree toolchain manifest shared by CTest and direct scripts through
  `tests/toolchain.py`; use `tests/run.py --exec` for ad-hoc commands. `tests/closeout.py`
  automatically runs the diff/adversarial gates and 51 static checks.
- The 0.0.48 development test plan and runtime modularization design are frozen, and the
  fixed fixtures are registered. M0 baseline, fixture validation and arena prototype
  measurements pass. M1 4 KiB alignment, section GC, explicit roots and B1 also pass;
  M2 runtime modules, function sections and helper isolation, and M3 `D+1` frames, dual arenas
  and bounded input/decimal buffers also pass. M4 S11 gates, real allocator 16-byte alignment,
  four-profile maximum-token/mixed reads and local M5 closeout are complete. Current verification
  status is in [README.en.md](../README.en.md); gate conclusions are in [gate status](gates/README.en.md).
- Every implementation assesses adversarial coverage, runs the full adversarial suite and
  completes a `review-tc-code` self-review by default, primarily targeting the C/H
  implementation under `src/**/*.c` and `src/**/*.h`; Python files are supporting test,
  evidence and toolchain code. CI/ASan/Release and the PR template expose the same gates.
- Test infrastructure supports bounded `--jobs`, Linux procfs/cached macOS libproc process
  snapshots, incremental mutation builds and observational `TC_TEST_METRICS=1` counters.
  Harness case/cleanup deadlines are independent, with concurrent stress and
  deadline/cleanup/process-identity adversarial entries. Product tools resolve from
  `TC_BUILD_DIR`, permission-negative tests drop to `nobody`, and LEX fuzz uses deterministic
  shards without reducing total coverage; see [tests/README.md](../tests/README.md) for details.
- Host code uses strict C11 and POSIX 2008; implementation conventions are in
  [`src/CONTRACTS.md`](../src/CONTRACTS.md#implementation-language-and-host-boundary).
- The 0.0.49 backend efficiency design and development test plan are frozen;
  M0a–M4 implementation is complete and G13 is PASS. The sequence is defined in
  [TC Development Goal Plan](TC开发目标规划-0.0.48-0.0.56.md). Optional
  SSA/regalloc/inlining passes are not implemented.
- No C host public library, embedding API or ABI is provided; the private entry
  points are `tc`/`tc-vm`/`tc-aot`.
- Both 32/64 are targets; `usize`/`isize` are platform-word types (§13.2.1/§13.2.2).

## README organization

Subdirectory READMEs use a consistent reading order:

1. purpose and scope;
2. quick start;
3. layout and entry points;
4. contracts and rules;
5. validation and evidence;
6. references.

Capability lists and test counts are maintained only in the root README,
`src/README.md`, `src/CONTRACTS.md` and `tests/README.md`; subdirectory READMEs
link to those sources instead of duplicating facts that can become stale.

## 0.0.49 online documentation site

The online site is generated from the current frozen Markdown rather than a separately maintained
specification copy. The generator validates [source SHA-256 values](site/backend-efficiency-sources.json)
and labels each page with branch, commit and generation time:

```sh
python3 tests/tools/backend_efficiency_docs_site.py --check
python3 tests/tools/backend_efficiency_docs_site.py --output .tmp/backend-efficiency-site
```

`docs.cleanup` runs the source-hash check; update the binding manifest whenever an authoritative
document changes.

## Repository documents

| Document | Purpose |
| -------- | ------- |
| [README.en.md](../README.en.md) | Project entry, build and current status |
| [CHANGELOG.en.md](../CHANGELOG.en.md) | Current delivery status and unreleased planning |
| [CONTRIBUTING.en.md](../CONTRIBUTING.en.md) | Contribution workflow |
| [CODE_OF_CONDUCT.en.md](../CODE_OF_CONDUCT.en.md) | Code of conduct |
| [SECURITY.en.md](../SECURITY.en.md) | Security reporting |
| [AGENTS.md](../AGENTS.md) | Agent guide |
| [StepCode project resources](../.stepcode/README.md) | On-demand skills and closeout prompt entry point |

Historical implementation and old design documents live only in git tags.
