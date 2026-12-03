# Gate status (0.0.46–0.0.48)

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
| G12 | 0.0.48 bare-metal size reduction and runtime modularization | **IN PROGRESS (M0–M3 PASS)** | [M0 record](TC-M0基线记录-0.0.48.md), [M1 record](TC-M1链接布局记录-0.0.48.md), [M2 record](TC-M2运行时模块记录-0.0.48.md), [M3 record](TC-M3运行时缓冲记录-0.0.48.md) |

## Current conclusion

- G0–G11 PASS.
- The 0.0.48 development test plan and runtime modularization design are frozen, and the
  fixed fixtures are registered. M0 baseline, fixture validation and arena prototype
  measurements pass. M1 4 KiB alignment, section GC, explicit roots and B1 also pass;
  M2 module/section granularity and helper isolation also pass; M3 `D+1` frames, dual arenas and bounded input/decimal buffers also pass; M4–M5/G12 have not started.
- The current suite registers 117 CTests (58 fast); closeout runs 2 automation gates and 51 static checks; the CI
  preset runs 116 tests after excluding the resource-heavy
  `conformance.s10_long_branch`; `vm.gdb.protocol` has 451 checks.
- M0–M3 focused tests, all 58 fast tests, all 9 adversarial entries, the current 117-test suite,
  both automation gates and all 51 static checks pass; all 9 critical and 39 M1–M3 layout mutants are killed.
- Test infrastructure supports bounded `--jobs`, Linux procfs/cached macOS libproc process
  snapshots, targeted incremental mutation builds and observational
  `TC_TEST_METRICS=1` timing/subprocess counters. Harness case/cleanup deadlines are
  independent, with concurrent stress and deadline/cleanup/process-identity adversarial entries.
- The build-tree toolchain manifest unifies CTest and direct-script environments.
  `tests/run.py --exec` is the ad-hoc entry point; `tests/closeout.py` runs the diff/adversarial
  gates and 51 static checks automatically, with explicit CI/ASan/Release gate steps.
- Release gates validate automatic/manual tag commit/tag binding and signed
  evidence, and require SHA-pinned actions, read-only default permissions, no
  `pull_request_target` or fail-open steps, commit-bound evidence queries and
  identity-scoped candidate cleanup.
- Fixed Linux CI real-gdb signed evidence across all four profiles passed the release audit.
  Local, SKIP or incomplete evidence cannot close G11.
- Current capabilities, implementation boundaries and full reproduction commands are in the
  [README](../../README.md), [AGENTS](../../AGENTS.md) and [tests/README](../../tests/README.md).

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
| Critical source mutants | `adversarial.mutation` (9/9 killed) |

## 0.0.48 M1 evidence entry points

| Scope | Current evidence |
| ---- | --------------- |
| Four-profile B1, 4 KiB, GC, roots, ICF and flat repetition | `toolchain.size_baseline`, `toolchain.runtime_layout` |
| M1 failure closure and negative mutants | `adversarial.runtime_layout` (49 checks, 20/20 killed) |
| Parallelism, process snapshots, incremental mutation and metrics | `tests/README.md`, `src/CONTRACTS.md` |

## 0.0.48 M2 evidence entry points

| Scope | Current evidence |
| ---- | --------------- |
| Runtime modules, type-specific helpers and mixed reads | `runtime.unit`, `toolchain.runtime_layout` |
| Function/descriptor GC, module closure, helper isolation and named sections | `toolchain.runtime_layout`, `conformance.s8_artifact` |
| M2 module/helper/section adversaries | `adversarial.runtime_layout` (75 checks, 35/35 killed) |
| Automated adversarial/diff gates and static closeout | `tests/closeout.py --gates-only`, `tests/closeout.py` |

## 0.0.48 M3 and harness evidence entry points

| Scope | Current evidence |
| ----- | --------------- |
| `D+1` frames, 64/384 KiB dual arenas, 16 KiB tokens/replay and geometric decimal growth | `runtime.unit`, `toolchain.runtime_layout`, `toolchain.arena_prototype` |
| M3 BSS/arena/status failure closure | `adversarial.runtime_layout` (100 checks, 39/39 killed) |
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
