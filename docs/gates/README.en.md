# Gate status (0.0.46–0.0.51)

This directory keeps only current gate conclusions and reproducible evidence entry points.
Round-by-round audits, fix logs, historical commits and environment snapshots remain in git history.
GitHub Releases, CI runs, issues and online pages are publication provenance only, not gate or
semantic authorities.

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
| G8 | S8 full semantics, runtime and differential | **PASS** | [G8](TC-G8门禁报告-0.0.46.md) |
| G9 | S9 freestanding/bare metal and 32-bit backends | **PASS** | [G9](TC-G9门禁报告-0.0.46.md) |
| G10 | S10 multi-target expansion and long-term regression | **PASS** | [G10](TC-G10门禁报告-0.0.46.md) |
| G11 | 0.0.47 toolchain and project model | **PASS** | [G11](TC-G11门禁报告-0.0.47.md) |
| G12 | 0.0.48 bare-metal size reduction and runtime modularization | **PASS** | [G12](TC-G12门禁报告-0.0.48.md) |
| G13 | 0.0.49 backend execution efficiency | **PASS** | [G13](TC-G13门禁报告-0.0.49.md) |
| G14 | 0.0.50 inline assembly and private intrinsics | **PASS** | [Gate report](TC-G14门禁报告-0.0.50.md), [Development test plan](../plans/TC开发计划-0.0.50.md), [Detailed design](../designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md) |
| G15 | 0.0.51 release orchestration and safety | **PASS** | [Gate report](TC-G15门禁报告-0.0.51.md), [Development test plan](../plans/TC开发计划-0.0.51.md), [Detailed design](../designs/TC发布编排详细设计-0.0.51.md) |

## Current conclusion

- G0–G15 PASS. The 0.0.50 standard, design and development test plan are frozen; G14-A–G14-H pass,
  branch closeout is complete and v0.0.50 is released.
- Version 0.0.51 is released: the toolchain version is 0.0.51 and G15 passes. Candidate bundles depend on the macOS host job; the Release gate validates annotated gate tags, queries Releases directly by tag, permits draft recovery only through manual dispatch, waits for tag CI/ASan with a bounded timeout, and rejects duplicate publication. Branch CI/ASan, signed G11 evidence, the Release gate, both platform builds and Publish all succeeded.
- 0.0.50 defines AOT-only raw asm, 52 source opcodes, 53 internal IR opcodes, 87 diagnostic codes and
  the private intrinsics boundary. The schema 2 manifest is generated from 50 cases and 135 real source/descriptor files with sidecars and covers 100 structural requirements. `frontend.inline_asm`, `ir.asm_intrinsics`, `backend.inline_asm_shape`, `backend.asm_execution`, `runtime.intrinsics`, `conformance.s12_inline_asm`, `determinism.s12` and `adversarial.inline_asm` are real product suites.
- The 0.0.50 registry uses only TC core types and helper calling conventions are not ABI. Directive
  rejection covers labels, statement separators and block comments; all dot-prefixed symbol candidates
  (including section symbols) are rejected, and object-symbol audits cover `STT_SECTION`, LOCAL mapping
  symbols and raw same-name GLOBAL UND entities.
- 0.0.50 implementation hardening covers non-wrapping layout/frame/argument-copy arithmetic,
  VM field ranges, import/diagnostic budgets, linear duplicate checks, binary sidecar limits
  and same-UID/GID and cross-user GDB access through `adversarial.security_hardening`; an empty
  `tests/` directory safely reports `0 tests`, non-directory roots and socket entries are
  usage errors, and root replacement races fail closed through `project.test_runner`.
- The current suite registers 161 CTests (81 fast); closeout runs 2 automation gates and 51 closing checks, with 48 CTest records reused and three independent audits parallelized. PRs run fast/impacted tests; pushes/tags run the full Linux core/gates/closeout matrix plus the privileged GDB peer gate, while macOS runs fast tests and representative AOT smoke tests. `conformance.s10_long_branch` is covered by release-only and nightly runs. `vm.gdb.protocol` has 452 checks. The 0.0.50 M4 full CTest 158/158, adversarial 20/20, focused ASan/UBSan 12/12 and closeout 51/51 pass; 29 critical source/evidence mutants and 44 layout mutants are killed.
- The 0.0.49 full CTest 141/141, adversarial 15/15, ASan/UBSan 140/140 and closeout 51/51 pass. All 27
  critical source/evidence mutants and 44 layout mutants are killed.
- Test infrastructure supports `TC_TEST_JOBS`/CTest resource groups, single-process or sharded acceptance
  scheduling with historical timing weights, identity-bound resume, 48-of-51 closeout evidence reuse,
  candidate evidence bundles, PR impact analysis, acceptance timing reports, Linux procfs/cached macOS
  libproc process snapshots, targeted incremental mutation builds and observational `TC_TEST_METRICS=1`
  counters. Harness case and cleanup deadlines are independent.
- Performance reports validate frozen calibration, current toolchain and baseline binding; environment B0
  may only increase frozen iteration counts. Review evidence uses the shared schema with
  JSON/JUnit/worktree/output-identity integrity checks. Product tools resolve from `TC_BUILD_DIR`;
  permission-negative tests drop root privileges to `nobody`.
- Raw-asm object audits cover literal-pool external symbols, exact mapping-symbol classification,
  comment/string separation and ELF REL addends. Raw-line/label/range/token lookups are indexed, with
  same-section multi-range, cross-section and scale regressions. CI checks required tools and tracked
  inline-asm fixtures and fails immediately on omissions.
- Release gates validate automatic/manual tag commit/tag binding, candidate/ASan acceptance bundles and
  signed evidence from the independent `GDB Evidence` workflow. They require SHA-pinned actions,
  read-only default permissions, no `pull_request_target` or fail-open steps, commit-bound evidence
  queries and identity-scoped candidate cleanup. Version 0.0.51 also requires candidate bundles to
  depend on the macOS host job, a bounded wait for successful tag CI and ASan runs, and duplicate-release
  protection. Release runs only release-only long-branch,
  branch-diff and release-audit checks; nightly independently runs performance, long-term and extended fuzz.
- Current capabilities, implementation boundaries and reproduction commands are in the
  [README](../../README.md), [AGENTS](../../AGENTS.md) and [tests/README](../../tests/README.md).

## Evidence entry points

| Version | Current evidence |
| ------- | ---------------- |
| 0.0.47 | `cli.contract`, `project.*`, `linemap.unit`, `p4a.debug`, `t1.observe`, `t2.debug`, `t2.gdb`, `gdb_journal.unit`, `gdb_rsp.unit`, `vm.gdb.*`, `toolchain.debug_elf`, `toolchain.g11_evidence`, `t4.diag`, `toolchain.diag_json`, `toolchain.presets`, `toolchain.reduce`, `release.t6_repro` |
| 0.0.48 | `toolchain.runtime_size_fixtures`, `toolchain.size_baseline`, `toolchain.runtime_layout`, `toolchain.arena_prototype`, `runtime.unit`, `runtime.allocator`, `conformance.s11_artifact`, `conformance.s11_runtime_alloc`, `determinism.s11` |
| 0.0.49 | `toolchain.backend_efficiency_*`, `backend.opt_facts`, `backend.frame_analysis`, `backend.report`, `backend.execution`, `backend.asm_shape`, `backend.frame_abi`, `backend.float_fuzz`, `backend.report_cli`, `backend.perf` |
| 0.0.50 admission/M0b | `toolchain.inline_asm_fd`, `toolchain.inline_asm_m0a`, `toolchain.inline_asm_b0`, `adversarial.inline_asm_gate`, `adversarial.inline_asm_m0b` |
| 0.0.50 product | `frontend.inline_asm`, `ir.asm_intrinsics`, `backend.inline_asm_shape`, `backend.asm_execution`, `runtime.intrinsics`, `conformance.s12_inline_asm`, `determinism.s12`, `adversarial.inline_asm` |
| 0.0.50 release hardening | `adversarial.release_workflow`, `adversarial.backend_efficiency_m0a`, `conformance.abi_reverse`, `tests/tools/abi_mutation_audit.py`, CI required-tool and tracked-fixture checks |
| 0.0.50 implementation security | `adversarial.security_hardening`, `vm.gdb.protocol`, `project.test_runner`, `src/CONTRACTS.md` |
| 0.0.50 acceptance infrastructure | `tests/acceptance.py`, `tests/closeout.py`, `tests/tools/acceptance_bundle.py`, `tests/tools/test_impact.py`, CI/ASan/GDB Evidence/nightly workflows |
| 0.0.51 release orchestration | `adversarial.release_workflow`, `release.s10_audit`, macOS `test-host` dependency, annotated gate-tag identity/ancestry, direct Release lookup, manual draft recovery, bounded tag CI/ASan wait and duplicate-release protection |
| 0.0.52 M0 | [PhaseSpec](../plans/TC-PhaseSpec-0.0.52.json), [development test plan](../plans/TC开发计划-0.0.52.md), [PhaseSpec schema](schemas/frontend-memory-phase-spec.schema.json), [fixture manifest schema](schemas/frontend-memory-fixture-manifest.schema.json), [frontend memory report schema](schemas/frontend-memory-report.schema.json), [G16 evidence schema](schemas/g16-evidence.schema.json); M0 is frozen and G16a/G16b are not yet accepted |

All 0.0.50 product entry points are implemented as real suites and G14 PASS.
Conclusions, reproduction commands and current limits are in the
[0.0.48 record](TC-G12门禁报告-0.0.48.md), [0.0.49 record](TC-G13门禁报告-0.0.49.md) and
[0.0.50 admission record](TC-G14门禁报告-0.0.50.md); the 0.0.51 release-gate
conclusion is in the [G15 record](TC-G15门禁报告-0.0.51.md).

## Adversarial review evidence

Adversarial review JSON uses the [shared schema](schemas/adversarial-review-evidence.schema.json) and
records the candidate commit, toolchain versions, results, extra-test commands, artifact SHA-256 values
and findings. `tests/tools/review_evidence_collect.py` collects evidence from the build-tree toolchain
manifest, CTest JUnit reports and artifacts, binds identity to the current origin/branch/HEAD, and rejects
SKIP, disabled, empty/nested/count-only JUnit, hidden failure nodes, invalid timestamps and invalid counts.
`tests/tools/review_evidence_check.py` provides positive/negative validation consumed by
`toolchain.presets` and `release.s10_audit`. It does not replace CTest transcripts, release audits or
signed G11 evidence.

## Gate record template

Each gate record keeps only:

1. conclusion and scope;
2. evidence entry points;
3. reproduction commands;
4. current limitations.

Normative sources are always the repository standard, design, development test plan and independent
oracles; gate records do not add or relax requirements.
