# Documentation map

This directory is organized by document category: language standards, detailed designs,
development plans, release/review processes and gate evidence.
Chinese: [README.md](README.md)。

## Directory layout

| Directory | Contents |
| --- | --- |
| [`standards/`](standards/) | Language and compiler specifications |
| [`designs/`](designs/) | Compiler, runtime, toolchain, project model and version designs |
| [`plans/`](plans/) | Development roadmap and versioned development/test plans |
| [`process/`](process/) | Release process, adversarial testing and review policy |
| [`gates/`](gates/) | Gate status, milestone records and review-evidence schema |

## Authority and external-evidence boundary

- Language semantics, design contracts and acceptance expectations are defined by repository
  standards, designs, test plans and independent oracles.
- GitHub Releases, CI runs, issues and online pages are publication provenance only, not semantic
  or verification authorities.
- Stable external standards such as IEEE 754, AAPCS and the RISC-V ABI may remain normative references.
- Gate records must provide repository test entry points, reproduction commands and current conclusions.

## Core documents

### Language standards

| Document | Purpose |
| --- | --- |
| [TC Language and Compiler Specification 0.0.46](standards/TC语言及编译器标准-0.0.46.md) | Clean-sheet baseline: syntax, semantics, diagnostics, compiler requirements and platform profiles (80 codes) |
| [TC Language and Compiler Specification 0.0.50](standards/TC语言及编译器标准-0.0.50.md) | Frozen and released 0.0.50: AOT inline assembly, 52 source opcodes, 87 diagnostics and private intrinsics boundary |

### Detailed designs

| Document | Purpose |
| --- | --- |
| [TC Native Compiler Design 0.0.46](designs/TC原生编译器设计说明书-0.0.46.md) | Flat TAC IR, semantic runtime, platform profiles, backend and phasing |
| [TC Development and Debugging Toolchain 0.0.47](designs/TC开发调试工具链-0.0.47.md) | Toolchain scope, interface contracts and current capabilities |
| [TC Project Model 0.0.47](designs/TC工程模型-0.0.47.md) | Project layout, `tc.project`, init/test, root anchor and path rules |
| [TC Runtime Modularization Design 0.0.48](designs/TC运行时模块化设计-0.0.48.md) | Modules, private APIs, build/link, arenas and error model |
| [TC Backend Efficiency Design 0.0.49](designs/TC后端执行效率设计-0.0.49.md) | Access facts, frames/calls, floating point, reports and backend capabilities |
| [TC Inline Assembly and Runtime Intrinsics Design 0.0.50](designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md) | Raw asm, diagnostics, IR, backends, line maps and private intrinsics |
| [TC Front-end Memory Optimization Design 0.0.52](designs/TC前端内存优化设计-0.0.52.md) | Front-end lifetimes, containers, parse layout, DI, retained index, IR ownership and telemetry |
| [TC Compile-performance Architecture and Algorithmic Complexity Design 0.0.53](designs/TC编译性能架构与算法复杂度设计-0.0.53.md) | Front-end hot paths, field/CT/label indexes, deterministic direct mappings, telemetry and AOT source-file locations |
| [TC Shared Stage Contracts 0.0.51–0.0.61](designs/TC阶段共同契约-0.0.51-0.0.61.md) | Cross-stage invariants, SLI, capability matrices, deterministic events, resource accounting, acceptance matrix and M0 freeze checklist |

#### Detailed designs for 0.0.51–0.0.61

| Version | Detailed design |
| --- | --- |
| 0.0.51 | [TC Release Orchestration Detailed Design 0.0.51](designs/TC发布编排详细设计-0.0.51.md) |
| 0.0.52 | [TC Front-end Memory Optimization Design 0.0.52](designs/TC前端内存优化设计-0.0.52.md) |
| 0.0.53 | [TC Compile-performance Architecture and Algorithmic Complexity Design 0.0.53](designs/TC编译性能架构与算法复杂度设计-0.0.53.md) |
| 0.0.54 | [TC Dynamic Memory and Host Objects Detailed Design 0.0.54](designs/TC动态内存与宿主对象详细设计-0.0.54.md) |
| 0.0.55 | [TC Frame Region Detailed Design 0.0.55](designs/TC帧内Region详细设计-0.0.55.md) |
| 0.0.56 | [TC Standard Library I/O Detailed Design 0.0.56](designs/TC标准库IO详细设计-0.0.56.md) |
| 0.0.57 | [TC Deterministic Interrupt Runtime Detailed Design 0.0.57](designs/TC确定性中断运行时详细设计-0.0.57.md) |
| 0.0.58 | [TC Static Tasks and Scheduling Detailed Design 0.0.58](designs/TC静态任务与调度详细设计-0.0.58.md) |
| 0.0.59 | [TC AOT Target Boundary Detailed Design 0.0.59](designs/TC-AOT目标边界详细设计-0.0.59.md) |
| 0.0.60 | [TC Execution Facts Detailed Design 0.0.60](designs/TC执行事实层详细设计-0.0.60.md) |
| 0.0.61 | [TC TAC Optimizer Detailed Design 0.0.61](designs/TC-TAC优化器详细设计-0.0.61.md) |

### Development goals and test plans

| Document | Purpose |
| --- | --- |
| [TC Development Test Plan 0.0.46](plans/TC开发测试计划-0.0.46.md) | S0–S10 stages, gates, coverage and traceability |
| [TC Development Goal Plan 0.0.51–0.0.61](plans/TC开发目标规划-0.0.51-0.0.61.md) | Product outcomes, subphases, gates, dependencies, release trains and unified acceptance |
| [TC Development Test Plan 0.0.48](plans/TC开发计划-0.0.48.md) | 0.0.48 development/test plan and G12 gate |
| [TC Development Test Plan 0.0.49](plans/TC开发计划-0.0.49.md) | M0a–M4, performance criteria, test system and G13 gate |
| [TC Development Test Plan 0.0.50](plans/TC开发计划-0.0.50.md) | M0a–M4, four-profile capability matrix, test system and G14 gate |
| [TC Development Test Plan 0.0.51](plans/TC开发计划-0.0.51.md) | Release identity, gate tags, R0 train and G15 acceptance |
| [TC Development Test Plan 0.0.52](plans/TC开发计划-0.0.52.md) | M0–M5, memory baselines, dual-threshold performance and G16a/G16b acceptance |
| [TC PhaseSpec 0.0.52](plans/TC-PhaseSpec-0.0.52.json) | Machine-readable G16a/G16b scope, metrics, fixtures, acceptance, conditional items and rollback contract |
| [TC Development Test Plan 0.0.53](plans/TC开发计划-0.0.53.md) | G16c fixtures, metrics, sampling, CTests, 16 mutations, stage exits and rollback |
| [TC PhaseSpec 0.0.53](plans/TC-PhaseSpec-0.0.53.json) | Machine-readable G16c scope, metrics, fixtures, AC/Oracle/mutation mappings, conditional items and rollback |
| [TC G16c Acceptance Plan 0.0.53](plans/TC-G16c验收方案-0.0.53.md) | G16c evidence levels, independent Oracles, hard gates, evidence validator and sign-off checklist |
| [TC Development Test Plan 0.0.54](plans/TC开发计划-0.0.54.md) | SLI, type descriptors, metadata region, generational objects, typed allocator and G17 |
| [TC Development Test Plan 0.0.55](plans/TC开发计划-0.0.55.md) | Region, fixed mark depth, SLI escape checks, budgets and G18 |
| [TC Development Test Plan 0.0.56](plans/TC开发计划-0.0.56.md) | G19a caller-buffer I/O, G19b Region formatting and compatibility |
| [TC Development Test Plan 0.0.57](plans/TC开发计划-0.0.57.md) | ISR event queue, safe-point dispatch, record/replay and G20 |
| [TC Development Test Plan 0.0.58](plans/TC开发计划-0.0.58.md) | TaskDesc, schedule table, RAM manifest, channels and G21 |
| [TC Development Test Plan 0.0.59](plans/TC开发计划-0.0.59.md) | Continuous target manifest, independent artifact decoding and G22 |
| [TC Development Test Plan 0.0.60](plans/TC开发计划-0.0.60.md) | G23a execution facts, G23b VM run state and independent go/no-go |
| [TC Development Test Plan 0.0.61](plans/TC开发计划-0.0.61.md) | Initial TAC passes, analysis invalidation, source observation mapping and G24 |

### Process and review

| Document | Purpose |
| --- | --- |
| [TC release process](process/TC发布流程.md) | Candidate commit, signed evidence, master fast-forward, tag, Release and gate closure |
| [Adversarial testing and review plan](process/对抗性测试与审查方案.md) | Independent oracles, mutation, filesystem identity, review evidence and release gates |

## Gates and evidence

| Document | Purpose |
| --- | --- |
| [Gate status](gates/README.en.md) | Current gate conclusions and evidence entry points |
| [G12 gate record](gates/TC-G12门禁报告-0.0.48.md) | 0.0.48 gate conclusion, internal validation entry points and current limits |
| [G13 gate record](gates/TC-G13门禁报告-0.0.49.md) | 0.0.49 M0a–M4/G13 conclusion, Bf, full validation and current limits |
| [G14 gate record](gates/TC-G14门禁报告-0.0.50.md) | 0.0.50 raw asm/intrinsics/G14 conclusion, evidence entry points and current limits |
| [G15 gate record](gates/TC-G15门禁报告-0.0.51.md) | 0.0.51 release orchestration/local conclusion, evidence entry points and current limits |
| [0.0.52 M0 record](gates/TC-M0基线记录-0.0.52.md) | Frontend-memory thresholds, B0 evidence, reproduction commands and current limits |
| [0.0.52 M1 record](gates/TC-M1记录-0.0.52.md) | Parse hot-spot optimization, FM-00 B1, evidence entry points and current limits |
| [0.0.52 M2 record](gates/TC-M2记录-0.0.52.md) | SEM DI sparsification, FM-00 B2, evidence entry points and current limits |
| [0.0.52 M3 record](gates/TC-M3记录-0.0.52.md) | Lifecycle partitions, retained index, deep IR freeze, B3 and 50 adversarial rounds |
| [0.0.52 G16a record](gates/TC-G16a门禁报告-0.0.52.md) | Core frontend-memory gate, Bfa, stress tests, evidence bundle and current-candidate formal-freeze status |
| [0.0.52 G16b record](gates/TC-G16b门禁报告-0.0.52.md) | Scale-expansion gate, Bfa/Bfb, M4 N/A, reproducible builds and dual-bundle evidence chain |
| [0.0.53 M0 record](gates/TC-M0记录-0.0.53.md) | G16c hotspot classification, B0 evidence, frozen thresholds and reproduction commands |
| [0.0.53 M1 record](gates/TC-M1记录-0.0.53.md) | SEM/IRGen local indexes, statement mapping, B1, adversarial coverage and current limits |
| [0.0.53 M2 record](gates/TC-M2记录-0.0.53.md) | Member/field/CT/IR/label maps, B2, adversarial coverage and current limits |
| [Adversarial review evidence schema](gates/schemas/adversarial-review-evidence.schema.json) | Commit, toolchain, results, artifact digests and findings structure |
| [Acceptance bundle manifest schema](gates/schemas/acceptance-bundle-manifest.schema.json) | Candidate/ASan content identity, phase summaries, evidence and file hashes |
| [Acceptance bundle provenance schema](gates/schemas/acceptance-bundle-provenance.schema.json) | Repository, workflow, run, event, ref, timestamp and runner identity for a bundle |
| [Frontend memory report schema](gates/schemas/frontend-memory-report.schema.json) | Field, type and RSS boundaries for 0.0.52 deterministic-core and full observational reports |
| [G16 evidence schema](gates/schemas/g16-evidence.schema.json) | PhaseSpec, fixture, measurement, test, mutation, conditional-item and rollback identity for G16a/G16b |
| [Frontend memory PhaseSpec schema](gates/schemas/frontend-memory-phase-spec.schema.json) | Machine-readable shape for 0.0.52 scope, metrics, fixtures, acceptance, conditional items and rollback |
| [Frontend memory fixture manifest schema](gates/schemas/frontend-memory-fixture-manifest.schema.json) | Generator, real fixture hashes, byte counts and topology contract |
| [Frontend performance PhaseSpec schema](gates/schemas/frontend-performance-phase-spec.schema.json) | Machine-readable G16c scope, metrics, fixtures, AC/Oracle/mutation mappings, freeze conditions and rollback |
| [Frontend performance report schema](gates/schemas/frontend-performance-report.schema.json) | G16c multi-file sources, per-index statistics, raw samples, aggregates and layered time/memory reports |
| [Frontend performance fixture manifest schema](gates/schemas/frontend-performance-fixture-manifest.schema.json) | G16c complete fixture file sets, per-file hashes, total bytes and topology |
| [G16c evidence schema](gates/schemas/g16c-evidence.schema.json) | G16c PhaseSpec, fixture, measurement, threshold, test, AC, mutation, conditional-item and rollback identity |

Milestone records for 0.0.48 and 0.0.49 remain under [`gates/`](gates/README.en.md), grouped by
version and stage.

## Current status

Current capabilities, verification scope and limits are maintained in
[README.en.md](../README.en.md). Test and evidence entry points are in
[tests/README.md](../tests/README.md), and gate conclusions are in
[gate status](gates/README.en.md). This page is navigation only and does not duplicate
capability lists or test counts.

- Current toolchain version is 0.0.52, language version is 0.0.50 and contract version is 2. G0–G16b PASS and v0.0.52 is released.
- G16c M0 is frozen with 40 scale fixtures, 17 semantic-boundary fixtures, 80 B0 reports, 15 formal thresholds and PhaseSpec commit binding, and the related CTests are registered. M1 local indexes and M2 member/field/CT/IR/label maps are implemented; the dynamic AOT source-file table remains M3 work, and G17 must wait for G16c to pass.
- 0.0.52 G16a/G16b PASS with active tags `gate-v0.0.52-g16a-corrective-9` and `gate-v0.0.52-g16b-corrective-5`; signed evidence, CI/ASan and Release acceptance are complete.
- Current contracts, tests and release process require exact rollback-tag binding, signed long-branch evidence, read-only default CI permissions and identity-checked AOT workspace cleanup.
- The 0.0.50 [language standard](standards/TC语言及编译器标准-0.0.50.md),
  [inline assembly/runtime intrinsics design](designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md)
  and [development test plan](plans/TC开发计划-0.0.50.md) are frozen; G14 PASS, branch closeout is complete and v0.0.50 is released.
- No C host public library, embedding API or ABI is provided; the private entry points are
  `tc`/`tc-vm`/`tc-aot`.
- Both 32/64 are targets; `usize`/`isize` are platform-word types.

## README organization

Subdirectory READMEs use a consistent reading order:

1. purpose and scope;
2. quick start;
3. layout and entry points;
4. contracts and rules;
5. validation and evidence;
6. references.

Capability lists and test counts are maintained only in the root README,
`src/README.md`, `src/CONTRACTS.md` and `tests/README.md`; subdirectory READMEs link to those
sources instead of duplicating facts that can become stale.

## Repository documents

| Document | Purpose |
| --- | --- |
| [README.en.md](../README.en.md) | Project entry, build and current status |
| [CHANGELOG.en.md](../CHANGELOG.en.md) | Current delivery status and unreleased planning |
| [CONTRIBUTING.en.md](../CONTRIBUTING.en.md) | Contribution workflow |
| [SECURITY.en.md](../SECURITY.en.md) | Security reporting |
| [AGENTS.md](../AGENTS.md) | Agent guide |
| [StepCode project resources](../.stepcode/README.md) | On-demand skills and closeout prompt entry point |
