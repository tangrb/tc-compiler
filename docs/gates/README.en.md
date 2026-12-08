# Gate status (0.0.46–0.0.49)

This directory keeps only the current gate conclusion and reproducible evidence
entry points. Round-by-round audits, fix logs, historical commits and environment
snapshots stay in git history rather than branch documentation.

| Gate | Stage | Result | Record |
| ---- | ----- | ------ | ------ |
| G0 | S0 contracts and test infrastructure | **PASS** | [G0](TC-G0门禁报告-0.0.46.md) |
| G1 | S1 LEX/SYN and flat parse IR | **PASS** | [G1](TC-G1门禁报告-0.0.46.md) |
| G2 | S2 module discovery and IMPORT | **PASS** | [G2](TC-G2门禁报告-0.0.46.md) |
| G3 | S3 names, types, conversions and layout | **PASS** | [G3](TC-G3门禁报告-0.0.46.md) |
| G4 | S4 CFG, DI, returns, calls, safety and annotations | **PASS** | [G4](TC-G4门禁报告-0.0.46.md) |
| G5 | S5 CT and IR freeze | **PASS** | [G5](TC-G5门禁报告-0.0.46.md) |
| G6 | S6 reference VM (W=32/64) | **PASS** | [G6](TC-G6门禁报告-0.0.46.md) |
| G7 | S7 AArch64 subset backend, toolchain and differential | **PASS** | [G7](TC-G7门禁报告-0.0.46.md) |
| G8 | S8 full semantics, runtime and full differential | **PASS** | [G8](TC-G8门禁报告-0.0.46.md) |
| G9 | S9 freestanding/bare metal and 32-bit backend | **PASS** | [G9](TC-G9门禁报告-0.0.46.md) |
| G10 | S10 multi-target expansion and long-term regression | **PASS** | [G10](TC-G10门禁报告-0.0.46.md) |
| G11 | 0.0.47 toolchain and project model | **PASS** | [G11](TC-G11门禁报告-0.0.47.md) |
| G12 | 0.0.48 bare-metal size reduction and runtime modularization | **PASS** | [G12 record](TC-G12门禁报告-0.0.48.md), [M4 record](TC-M4集成对抗记录-0.0.48.md) |
| G13 | 0.0.49 backend execution efficiency | **PASS** | [G13 record](TC-G13门禁报告-0.0.49.md), [M0a record](TC-M0a前置证据记录-0.0.49.md), [M0b record](TC-M0b实施基线记录-0.0.49.md), [M1 record](TC-M1字段复制记录-0.0.49.md), [M2 record](TC-M2帧调用记录-0.0.49.md), [M3 record](TC-M3浮点记录-0.0.49.md), [Development test plan §7](../TC开发计划-0.0.49.md), [Backend design](../TC后端执行效率设计-0.0.49.md) |

## Current conclusion

- G0–G13 PASS.
- The 0.0.49 backend efficiency design and development test plan are frozen; M0a–M4 implementation is complete, Bf and G13 are PASS, and the [v0.0.49 Release](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.49) is published.
- The 0.0.48 development test plan and runtime modularization design are frozen, and the
  fixed fixtures are registered. M0 baseline, fixture validation and arena prototype
  measurements pass. M1 4 KiB alignment, section GC, explicit roots and B1 also pass;
  M2 module/section granularity and helper isolation also pass; M3 `D+1` frames, dual arenas and bounded input/decimal buffers also pass. M4 adds S11 artifact/determinism gates, real allocator 16-byte alignment and four-profile maximum-token/mixed-read coverage; local M5 closeout is complete. The [v0.0.48 Release](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.48) closed G12. See the [TC release process](../TC发布流程.md).
- The current suite registers 141 CTests (68 fast); closeout runs 2 automation gates and 51 static checks; the CI
  preset runs 140 tests after excluding the resource-heavy
  `conformance.s10_long_branch`; `vm.gdb.protocol` has 451 checks.
- The 0.0.49 full CTest 141/141, adversarial 15/15, ASan/UBSan 140/140 and closeout 51/51 pass;
  all 27 critical source/evidence and 44 M1–M4 layout mutants are killed. [Release run 48028779874](https://github.com/tangrb/tc-compiler/actions/runs/48028779874) completed Gate, both platform builds and Publish successfully.
- Test infrastructure supports bounded `--jobs`, Linux procfs/cached macOS libproc process
  snapshots, targeted incremental mutation builds and observational
  `TC_TEST_METRICS=1` timing/subprocess counters. Harness case/cleanup deadlines are
  independent, with concurrent stress and deadline/cleanup/process-identity adversarial entries.
- Performance reports validate frozen calibration, current toolchain and B0 binding; online
  documentation is generated from frozen Markdown with source-hash checks; review evidence uses
  the shared schema with JSON, JUnit, worktree and output-identity integrity checks;
  product tools resolve from `TC_BUILD_DIR`;
  permission-negative tests drop to `nobody`, with missing accounts or non-traversable fixtures
  failing closed; LEX fuzz uses 8×25 deterministic shards with the original 200-trial sequence.
- The build-tree toolchain manifest unifies CTest and direct-script environments.
  `tests/run.py --exec` is the ad-hoc entry point; `tests/closeout.py` runs the diff/adversarial
  gates and 51 static checks automatically, with explicit CI/ASan/Release gate steps.
- Release gates validate automatic/manual tag commit/tag binding and signed
  evidence, and require SHA-pinned actions, read-only default permissions, no
  `pull_request_target` or fail-open steps, commit-bound evidence queries and
  identity-scoped candidate cleanup.
- Fixed Linux CI real-gdb signed evidence across all four profiles passed the release audit.
  Local, SKIP or incomplete evidence cannot close G11/G12.
- Current capabilities, implementation boundaries and full reproduction commands are in the
  [README](../../README.md), [AGENTS](../../AGENTS.md) and [tests/README](../../tests/README.md).

## 0.0.49 M0a evidence entry points

| Scope | Current evidence |
| --- | --- |
| Fixture manifest/traceability, report contract and capability matrix | `toolchain.backend_efficiency_manifest`, `toolchain.backend_efficiency_report` |
| RISC-V32 FP-state observer and three-backend generated-code state preservation | `toolchain.backend_efficiency_fp`, `toolchain.backend_efficiency_fp_state` (F32/F64 normal/NaN/Inf, strict traps, return bits, caller state, helper hits and timeouts) |
| Four-profile dynamic-insn/ELF calibration, repeats and cross-root protocol | `toolchain.backend_efficiency_perf`, `tests/fixtures/backend_efficiency/perf_workloads/calibration.json` |
| ARM32 frame-registry return balance | `conformance.s9_arm32`, `conformance.s9_arm32_interop`, `determinism.s9`, `adversarial.mutation` |
| M0a fail-closed checks | `adversarial.backend_efficiency_m0a` |

See the [M0a record](TC-M0a前置证据记录-0.0.49.md) for conclusions, reproduction commands and current limits.

## 0.0.49 M0b evidence entry points

| Scope | Current evidence |
| --- | --- |
| Host capabilities, access facts, frame analysis and report contract | `backend.opt_facts`, `backend.frame_analysis`, `backend.report` |
| Fixture static/runtime expectations and structural assertions | `backend.execution` |
| Four-profile B0, cross-root asm/obj/ELF/flat determinism and dynamic insns | `backend.perf`, `.tmp/build/backend-efficiency-b0.json` |
| M0b fail-closed checks | `adversarial.backend_efficiency_m0b` |

See the [M0b record](TC-M0b实施基线记录-0.0.49.md) for conclusions, reproduction commands and current limits.

## 0.0.49 M3 evidence entry points

| Scope | Current evidence |
| --- | --- |
| Four-profile floating-point execution, special bit patterns and fixed-seed fuzz | `backend.float_fuzz` |
| Native instructions, helper fallback and FP-state save/restore | `backend.float_fuzz`, `toolchain.backend_efficiency_fp`, `toolchain.backend_efficiency_fp_state` (F32/F64 normal/NaN/Inf, strict traps, return bits, caller state, helper hits and timeouts) |
| Four-profile B3 dynamic-instruction/ELF gates | `backend.perf`, `.tmp/build/backend-efficiency-b3.json` |
| M3 fail-closed checks | `adversarial.backend_efficiency_m3` |

See the [M3 record](TC-M3浮点记录-0.0.49.md) for conclusions, reproduction commands and current limits.

## Adversarial review evidence

Adversarial review JSON uses the [shared schema](schemas/adversarial-review-evidence.schema.json)
and records the candidate commit, toolchain versions, local/remote results, extra-test commands,
artifact SHA-256 values and findings. `tests/tools/review_evidence_collect.py` collects evidence from
the build-tree toolchain manifest, CTest JUnit reports and artifact files, binds identity to the
current origin/branch/HEAD, and rejects SKIP, disabled, empty/nested/count-only JUnit reports,
hidden failure nodes, invalid timestamps and invalid counts;
`tests/tools/review_evidence_check.py` provides positive/negative validation consumed by
`toolchain.presets` and `release.s10_audit`. It is a review summary, not a replacement for
CTest transcripts, release audits or signed G11 evidence.

## Gate record template

Each gate record keeps only the current conclusion and reproducible evidence:

1. conclusion and scope;
2. evidence entry points;
3. reproduction commands;
4. current limitations.

Round-by-round audits, fix logs, historical commits and environment snapshots stay in
git history rather than branch documentation.

## 0.0.48 M0 evidence entry points

| Scope | Current evidence |
| ---- | --------------- |
| Fixed fixtures, sidecars and case ids | `toolchain.runtime_size_fixtures` |
| Four-profile B0 (historical M0 baseline), ELF/section/BSS/archive closure | `toolchain.size_baseline` |
| Dual allocators, 16 KiB tokens, mixed reads and restart/replay | `toolchain.arena_prototype` |
| Semantics/input, diagnostics, pointers, filesystem identity, release workflows and M0 tool adversaries | `adversarial.semantics_oracle`, `adversarial.diagnostics`, `adversarial.pointer_state`, `adversarial.filesystem`, `adversarial.release_workflow`, `adversarial.runtime_size` |
| Critical source mutants | `adversarial.mutation` (current total is listed under “Current conclusion”) |

## 0.0.48 M1 evidence entry points

| Scope | Current evidence |
| ---- | --------------- |
| Four-profile B1, 4 KiB, GC, roots, ICF and flat repetition | `toolchain.size_baseline`, `toolchain.runtime_layout` |
| M1 failure closure and negative mutants | `adversarial.runtime_layout` |
| Parallelism, process snapshots, incremental mutation and metrics | `tests/README.md`, `src/CONTRACTS.md` |

## 0.0.48 M2 evidence entry points

| Scope | Current evidence |
| ---- | --------------- |
| Runtime modules, type-specific helpers and mixed reads | `runtime.unit`, `toolchain.runtime_layout` |
| Function/descriptor GC, module closure, helper isolation and named sections | `toolchain.runtime_layout`, `conformance.s8_artifact` |
| M2 module/helper/section adversaries | `adversarial.runtime_layout` |
| Automated adversarial/diff gates and static closeout | `tests/closeout.py --gates-only`, `tests/closeout.py` |

## 0.0.48 M4 evidence entry points

| Scope | Current evidence |
| ---- | ---------------- |
| Four-profile S11 artifacts, determinism and B1-to-final size gates | `conformance.s11_artifact`, `determinism.s11`, `toolchain.size_baseline` |
| Real allocator alignment and four-profile maximum-token/mixed reads | `runtime.allocator`, `conformance.s11_runtime_alloc` |
| Failure closure, internal-error/OOM separation and negative mutants | `adversarial.runtime_layout` (2 fault injections) |
| Committed branch-diff whitespace and review-evidence structure | `tests/closeout.py --base`, [evidence schema](schemas/adversarial-review-evidence.schema.json) |

## 0.0.48 M3 and harness evidence entry points

| Scope | Current evidence |
| ----- | --------------- |
| `D+1` frames, 64/384 KiB dual arenas, 16 KiB tokens/replay and geometric decimal growth | `runtime.unit`, `toolchain.runtime_layout`, `toolchain.arena_prototype` |
| M3 BSS/arena/status failure closure | `adversarial.runtime_layout` |
| Harness deadlines, cleanup budget, PID reuse, snapshot failure and libproc cache | `adversarial.harness_timeout` |
| Harness concurrent repeats under load | `harness.selftest_stress` |

## 0.0.47 evidence entry points

| Scope | Current evidence |
| ---- | --------------- |
| P0–P3 versions, CLI, initialization, manifest and paths | `cli.contract`, `project.manifest`, `project.init`, `project.init_fault`, `project.paths_unit`, `project.paths`, `project.paths_aot`, `project.test_runner` |
| P4a / T2 line maps and source mapping | `linemap.unit`, `p4a.debug`, `t2.debug`, `t2.gdb` |
| T1 observation | `t1.observe` |
| T3 GDB stub | `gdb_journal.unit`, `gdb_rsp.unit`, `vm.gdb.protocol`, `vm.gdb.semantics`, `vm.gdb.e2e` |
| P4b / G11 debug ELF and signed evidence | `toolchain.debug_elf`, `toolchain.g11_evidence`, `release.s10_audit` |
| T4–T6 diagnostics, test infrastructure and reproducible release | `t4.diag`, `toolchain.diag_json`, `toolchain.presets`, `toolchain.reduce`, `release.t6_repro`, `release.layout` |
| Development feedback and measurement | `determinism.s1_runner`, `toolchain.performance_baseline` (time and RSS are observations only) |
| Adversarial verification and release gates | `adversarial.semantics_oracle`, `adversarial.diagnostics`, `adversarial.pointer_state`, `adversarial.filesystem`, `adversarial.release_workflow`, `adversarial.runtime_size`, `adversarial.mutation`, `release.audit_selftest`, `release.s10_audit` |

The normative sources remain the [standard](../TC语言及编译器标准-0.0.46.md),
[design](../TC原生编译器设计说明书-0.0.46.md) and
[test plan](../TC开发测试计划-0.0.46.md); gate records never add or relax a requirement.
