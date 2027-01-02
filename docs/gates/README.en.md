# Gate status (0.0.46–0.0.54)

This directory keeps only current gate conclusions and reproducible evidence entry points.
Round-by-round audits, fix logs, historical commits and environment snapshots remain in git history.
GitHub Releases, CI runs, issues and online pages are publication provenance only, not gate or
semantic authorities.

## Document organization

- Each version has exactly one gate document; subgates, stages and conditional items are sections within it.
- Multi-gate versions use the parent gate name, for example `TC-G0-G10门禁报告-0.0.46.md` and `TC-G16门禁报告-0.0.52.md`.
- `docs.cleanup` enforces one gate document per version and fails closed on duplicates.

| Gate | Stage | Result | Record |
| ---- | ----- | ------ | ------ |
| G0 | S0 contracts and test infrastructure | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G1 | S1 LEX/SYN and flat parse IR | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G2 | S2 module discovery and IMPORT | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G3 | S3 names, types, conversions and layout | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G4 | S4 CFG, DI, returns, calls, safety and annotations | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G5 | S5 CT and IR freeze | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G6 | S6 reference VM (W=32/64) | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G7 | S7 AArch64 subset backend, toolchain and differential | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G8 | S8 full semantics, runtime and differential | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G9 | S9 freestanding/bare metal and 32-bit backends | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G10 | S10 multi-target expansion and long-term regression | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G11 | 0.0.47 toolchain and project model | **PASS** | [G11](TC-G11门禁报告-0.0.47.md) |
| G12 | 0.0.48 bare-metal size reduction and runtime modularization | **PASS** | [G12](TC-G12门禁报告-0.0.48.md) |
| G13 | 0.0.49 backend execution efficiency | **PASS** | [G13](TC-G13门禁报告-0.0.49.md) |
| G14 | 0.0.50 inline assembly and private intrinsics | **PASS** | [Gate report](TC-G14门禁报告-0.0.50.md), [Development test plan](../plans/TC开发计划-0.0.50.md), [Detailed design](../designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md) |
| G15 | 0.0.51 release orchestration and safety | **PASS** | [Gate report](TC-G15门禁报告-0.0.51.md), [Development test plan](../plans/TC开发计划-0.0.51.md), [Detailed design](../designs/TC发布编排详细设计-0.0.51.md) |
| G16a | 0.0.52 core frontend memory | **PASS** | [0.0.52 gate](TC-G16门禁报告-0.0.52.md), [Development test plan](../plans/TC开发计划-0.0.52.md), [Detailed design](../designs/TC前端内存优化设计-0.0.52.md) |
| G16b | 0.0.52 scale expansion | **PASS** | [0.0.52 gate](TC-G16门禁报告-0.0.52.md), [Development test plan](../plans/TC开发计划-0.0.52.md) |
| G16c | 0.0.53 compile-performance architecture and algorithmic complexity | **PASS** | [G16c record](TC-G16c门禁报告-0.0.53.md), [Development test plan](../plans/TC开发计划-0.0.53.md), [Detailed design](../designs/TC编译性能架构与算法复杂度设计-0.0.53.md), [PhaseSpec](../plans/TC-PhaseSpec-0.0.53.json), [Acceptance plan](../plans/TC-G16c验收方案-0.0.53.md) |
| G17a/G17b/G17c/G17d | 0.0.54 package model, module paths, enums, conditional compilation and dynamic memory | **G17a passes signed evidence and is passed in the catalog; G17b is implemented and locally validated, annotated gate tag `gate-v0.0.54-g17b-r2` is created, and signed CI evidence passes and the catalog records G17b as passed; G17c/G17d remain open** | [G17 record](TC-G17门禁报告-0.0.54.md), [Development plan](../plans/TC开发计划-0.0.54.md), [PhaseSpec](../plans/TC-PhaseSpec-0.0.54.json) |

## Current conclusion

- G0–G16c PASS; v0.0.52 is released. The released language/contract versions are 0.0.50/2, while the current development branch uses 0.0.54/3.
- G16a/G16b pass and are included in the v0.0.52 release; signed evidence, CI/ASan and Release acceptance are complete.
- G16c is PASS: active evidence commit `9849e3f56884e9772332f6a8f2d0571094b5acd4`, annotated rollback tag `gate-v0.0.53-g16c-corrective-4`. G16c is a mandatory prerequisite for G17, R1/`v0.0.52` is unchanged and G16c belongs to R2.
- 0.0.54/G17 M0 v2 is frozen, and M0 v3 adds conditional compilation and is frozen again. M1a/G17a is closed. M1b/G17b implements the enum frontend, CT, four diagnostics and underlying-integer lowering; six focused CTests, independent Oracles, `G17-MUT-14`–`G17-MUT-18`, full local CTest, closeout and the full adversarial suite pass. Expanded adversarial coverage includes all underlying types, literal/const_expr boundaries, hash collisions, cross-module CT start order, exact diagnostics, comparison/switch/sizeof edges and four-profile AOT ABI boundaries. Annotated gate tag `gate-v0.0.54-g17b-r2` is created; signed CI evidence passes and the catalog records G17b as passed. M2/G17c product behavior, independent Oracle and six formal mutations are complete, with no gate tag created; M3–M5/G17d remains unimplemented.
- The default suite registers 204 CTests (108 fast); the statistics build registers 233 CTests. Closeout runs 2 automation gates and 51 closing checks, with 48 CTest records reused and three independent audits parallelized.
- Test-flow acceleration passes core acceptance 177/177, gates 33/33, closeout 51/51 and the static checklist 51/51: four mutation shards, a shared `backend.perf` baseline with four profile entries, twelve frontend-memory report entries, versioned duration-weighted sharding, worktree impact analysis and resource-lock scheduling. Core plus gates cover all 209 effective CTest items.
- The Ninja + ccache build passes the same complete validation; cache launchers stay out of the semantic toolchain manifest, and hit rates/timings remain observational.
- Source modularization is complete: SEM, IRGen, the project test runner, AOT driver, three backend emitters and the GDBstub are split by responsibility. `toolchain.source_size` currently covers 233 C/H files with zero hard violations, an empty allowlist and 13 soft warnings.
- Evidence bundle v2 validates stage tag/commit, source/binary/toolchain identity, strict JUnit, structured mutation records, typed stress/reproducible/ASan/long-branch evidence, `time_sampling`, closeout logs/JUnit and an independent pass decision.
- Current gate contracts require rollback tags to point exactly at the evidence commit, separated Gate/Phase/Release Evidence, immutable catalog gate evidence references and a host matrix derived from measurement host reports. The R2 final candidate receives signed Release Evidence binding all passed train gates, N/A records for `not_applicable` gates, CI/ASan/G11, host matrix and artifact hashes. Release tags must be registered in the release catalog; default CI permissions remain read-only and AOT workspace replacement fails closed. `release.layout` covers symlinked-TMPDIR path redaction.
- PRs run fast/impacted tests. Pushes/`workflow_dispatch` run the full Linux core/gates/closeout matrix, while macOS provides parallel fast tests, AOT smoke tests and isolated long-branch evidence. CI layering, shards, platform evidence boundaries and bundle assembly are documented in [tests/README.md](../../tests/README.md).
- Test infrastructure provides bounded parallelism, identity-bound resume, evidence reuse, candidate bundles, fine-grained impact analysis, process-tree snapshots and targeted incremental mutation. Optional `macos-dev-cache` adds Ninja/ccache/sccache development acceleration; formal evidence builds keep compiler caching off by default. Cache launchers stay out of the semantic toolchain manifest, reproducible checks inherit generator/launcher configuration, and `acceptance_report.py` reports testcase, fixture-effective and batch-wall-clock durations. Cache-hit rates remain observational. Performance reports use frozen calibration and current toolchain identity only.
- Current capabilities, implementation boundaries and reproduction commands are in the
  [README](../../README.md), [AGENTS](../../AGENTS.md) and [tests/README](../../tests/README.md).

## Evidence entry points

| Version | Current evidence |
| ------- | ---------------- |
| 0.0.46 | [G0–G10 record](TC-G0-G10门禁报告-0.0.46.md), `frontend.unit`, `sem.unit`, `ct.unit`, `ir.unit`, `vm.unit`, S1–S10 conformance/differential/ABI/platform suites, `release.s10_audit` |
| 0.0.47 | `cli.contract`, `project.*`, `linemap.unit`, `p4a.debug`, `t1.observe`, `t2.debug`, `t2.gdb`, `gdb_journal.unit`, `gdb_rsp.unit`, `vm.gdb.*`, `toolchain.debug_elf`, `toolchain.g11_evidence`, `t4.diag`, `toolchain.diag_json`, `toolchain.presets`, `toolchain.reduce`, `release.t6_repro` |
| 0.0.48 | `toolchain.runtime_size_fixtures`, `toolchain.size_baseline`, `toolchain.runtime_layout`, `toolchain.arena_prototype`, `runtime.unit`, `runtime.allocator`, `conformance.s11_artifact`, `conformance.s11_runtime_alloc`, `determinism.s11` |
| 0.0.49 | `toolchain.backend_efficiency_*`, `backend.opt_facts`, `backend.frame_analysis`, `backend.report`, `backend.execution`, `backend.asm_shape`, `backend.frame_abi`, `backend.float_fuzz`, `backend.report_cli`, `backend.perf` |
| 0.0.50 admission/M0b | `toolchain.inline_asm_fd`, `toolchain.inline_asm_m0a`, `toolchain.inline_asm_b0`, `adversarial.inline_asm_gate`, `adversarial.inline_asm_m0b` |
| 0.0.50 product | `frontend.inline_asm`, `ir.asm_intrinsics`, `backend.inline_asm_shape`, `backend.asm_execution`, `runtime.intrinsics`, `conformance.s12_inline_asm`, `determinism.s12`, `adversarial.inline_asm` |
| 0.0.50 release hardening | `adversarial.release_workflow`, `adversarial.backend_efficiency_m0a`, `conformance.abi_reverse`, `tests/tools/abi_mutation_audit.py`, CI required-tool and tracked-fixture checks |
| 0.0.50 implementation security | `adversarial.security_hardening`, `vm.gdb.protocol`, `project.test_runner`, `src/CONTRACTS.md` |
| 0.0.50 acceptance infrastructure | `tests/acceptance.py`, `tests/closeout.py`, `tests/tools/acceptance_bundle.py`, `tests/tools/test_impact.py`, CI/ASan/GDB Evidence/nightly workflows |
| 0.0.51 release orchestration | `adversarial.release_workflow`, `release.s10_audit`, macOS `test-host` dependency, annotated gate-tag identity/ancestry, direct Release lookup, manual draft recovery, bounded tag CI/ASan wait and duplicate-release protection |
| 0.0.52 G16 | [G16 record](TC-G16门禁报告-0.0.52.md), [PhaseSpec](../plans/TC-PhaseSpec-0.0.52.json), [development test plan](../plans/TC开发计划-0.0.52.md), [PhaseSpec schema](schemas/frontend-memory-phase-spec.schema.json), [fixture manifest schema](schemas/frontend-memory-fixture-manifest.schema.json), [frontend memory report schema](schemas/frontend-memory-report.schema.json), [G16 evidence schema](schemas/g16-evidence.schema.json), `frontend.memory_*`, FM-14/FM-15 Bfa/Bfb, M4 N/A, `conformance.s10_long_branch`, `toolchain.frontend_memory_evidence`, `toolchain.frontend_memory_attestation`, full CTest, closeout, ASan/UBSan and catalog gate-evidence Release verification |
| 0.0.53 G16c | [G16c record](TC-G16c门禁报告-0.0.53.md), [PhaseSpec](../plans/TC-PhaseSpec-0.0.53.json), [fixture manifest](../../tests/fixtures/frontend_performance/manifest.json), [boundary manifest](../../tests/fixtures/frontend_performance/boundary/manifest.json), `toolchain.frontend_performance_*`, `frontend.performance_*`, `adversarial.frontend_local_index`, `adversarial.frontend_member_index`, `adversarial.frontend_source_file`, `adversarial.frontend_performance`, `adversarial.frontend_performance_mutations` and `adversarial.mutation` |
| 0.0.54 G17 M0 v2/v3 | [G17 record](TC-G17门禁报告-0.0.54.md), [PhaseSpec](../plans/TC-PhaseSpec-0.0.54.json), [PhaseSpec schema](schemas/g17-phase-spec.schema.json), [private contracts schema](schemas/g17-contracts.schema.json), [evidence schema](schemas/g17-evidence.schema.json), `toolchain.g17_contract`, `g17_evidence.py`, `gate_evidence.py`; M1a/G17a passes focused tests/mutations, full local CTest, closeout and the full adversarial suite, annotated gate tag `gate-v0.0.54-g17a-r2` is created, signed CI evidence passes and the catalog records G17a as passed; M1b/G17b implements six focused CTests, an independent Oracle, five formal mutations, expanded adversarial coverage, full local CTest, closeout and the full adversarial suite, annotated gate tag `gate-v0.0.54-g17b-r2` is created, signed CI evidence passes, and the catalog records G17b as passed; M2/G17c implements four focused CTests, an independent Oracle and six formal mutations without a gate tag; M3–M5/G17d remains unimplemented |
| 0.0.54 release catalog/evidence | [Release catalog and evidence model](../designs/TC发布目录与证据模型-0.0.54.md), [release catalog](../releases/trains.json), [catalog schema](schemas/release-catalog.schema.json), [evidence schema](schemas/release-evidence.schema.json), [N/A schema](schemas/gate-na.schema.json), [completed schema](schemas/gate-conditional.schema.json), `toolchain.release_catalog`, `toolchain.release_evidence`, `release_gate_evidence.py`, `g17_evidence.py`, `gate_evidence.py`, `adversarial.release_workflow`, immutable gate evidence references, conditional-gate N/A, measurement host reports, Release Evidence-triggered tag/publication and no full-matrix tag rerun |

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
