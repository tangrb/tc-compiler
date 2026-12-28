# Gate status (0.0.46–0.0.53)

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
| G16a | 0.0.52 core frontend memory | **PASS** | [Gate report](TC-G16a门禁报告-0.0.52.md), [Development test plan](../plans/TC开发计划-0.0.52.md), [Detailed design](../designs/TC前端内存优化设计-0.0.52.md) |
| G16b | 0.0.52 scale expansion | **PASS** | [Gate report](TC-G16b门禁报告-0.0.52.md), [Development test plan](../plans/TC开发计划-0.0.52.md) |
| G16c | 0.0.53 compile-performance architecture and algorithmic complexity | M0 frozen, M1/M2 implemented | [M0 record](TC-M0记录-0.0.53.md), [M1 record](TC-M1记录-0.0.53.md), [M2 record](TC-M2记录-0.0.53.md), [Development test plan](../plans/TC开发计划-0.0.53.md), [Detailed design](../designs/TC编译性能架构与算法复杂度设计-0.0.53.md), [PhaseSpec](../plans/TC-PhaseSpec-0.0.53.json), [Acceptance plan](../plans/TC-G16c验收方案-0.0.53.md) |

## Current conclusion

- G0–G16b PASS; v0.0.52 is released, and the current language/contract versions are 0.0.50/2.
- G16a/G16b active annotated tags are `gate-v0.0.52-g16a-corrective-9` and `gate-v0.0.52-g16b-corrective-5`. The existing `gate-v0.0.52-g16a` still points to `f3dcee3` and remains immutable.
- G16a preserves older arena blocks on release, enforces the time gate with frozen five-iteration sampling, binds reproducible builds to the candidate compiler, corrects `parse_other`/IR copied-byte telemetry and automates W32 DI. All M1–M3 memory, copied-byte, allocation-count, struct-size, DI and lifecycle targets pass.
- G16b Bfb budgets, M4 N/A, full CTest 175/175 and closeout 51/51 pass; signed evidence, CI/ASan and Release acceptance are complete.
- G16c M0 is frozen with 40 scale fixtures, 17 semantic-boundary fixtures, 80 B0 reports, 24 hotspot wiring checks, 15 formal thresholds and PhaseSpec commit binding. M1 local indexes and M2 member/field/CT/IR/label maps are implemented; the dynamic AOT source-file table remains M3 work. G16c remains a mandatory prerequisite for G17; R1/`v0.0.52` is unchanged and G16c belongs to R2.
- G16c M1 implements SEM/IRGen local-name indexes and the SEM statement-to-local direct map. B1 scale, repeatability and observational reports pass; `FP-CALL-40` records 221,136 local lookup operations against the frozen limit of 4,842,817. Eleven fixed local-index adversaries and three source mutants pass; M3 and the final G16c gate remain incomplete.
- G16c M2 implements SEM member/field indexes, SEM/retained declaration maps, CT function/declaration/local result maps, IR function/static-object maps, SEM/IRGen label indexes and filtered IMPORT conflict precheck indexes. Forty B2 deterministic_core reports, all 11 stage thresholds, full CTest 184/184 and adversarial CTest 26/26 pass. Wall-clock observations are mixed and require paired M4/Bfc validation; M3 and the final G16c gate remain incomplete.
- G16c M0 candidate `475944f4` passes full CTest 182/182 and closeout 51/51.
- The default suite registers 170 CTests (90 fast); the statistics build registers 184 CTests. Closeout runs 2 automation gates and 51 closing checks, with 48 CTest records reused and three independent audits parallelized.
- The G16a statistics build registers 175 CTests; evidence bundle v2 validates stage tag/commit, source/binary/toolchain identity, strict JUnit, structured mutation records, typed stress/reproducible/ASan/long-branch evidence, `time_sampling`, closeout logs/JUnit and an independent pass decision.
- Pre-release Homebrew Clang statistics-build verification for 0.0.52 passes: 175/175 CTests, 51/51 closeout checks, 79/79 critical source/evidence mutants, 82 frontend-memory fail-closed checks, 8/8 focused ASan/UBSan checks (plus one fixture setup) and 419 release-workflow adversarial checks.
- Current gate contracts require rollback tags to point exactly at the evidence commit, include long-branch log/JUnit evidence in the signed G16a/G16b bundles, default CI token permissions to read-only, and fail closed on AOT workspace replacement. `release.layout` covers symlinked-TMPDIR path redaction.
- PRs run fast/impacted tests with single-batch CTest for full fallback. Pushes/tags/`workflow_dispatch` run the full Linux core/gates/closeout matrix on a Release statistics build; pushes/tags also run the privileged GDB peer gate, while macOS runs parallel fast tests, representative AOT smoke tests and isolated long-branch evidence. Linux core excludes the macOS-B0-toolchain-bound `frontend.memory_time`; macOS produces isolated acceptance evidence, and Linux validates it against the macOS build artifact before merging it into the G16a/G16b bundles. ASan core excludes `frontend.memory_reproducible` and `frontend.performance_time`, which require non-sanitizer companion/candidate builds. Core uses four correctness and four fixed evidence shards. macOS build, host, long-branch evidence and G16 preparation share one job, and the final bundle is assembled, attested and uploaded on Linux to avoid repeated hosted-runner acquisition; long-branch log/JUnit evidence is included in the signed G16a/G16b bundles and rerun independently by Release.
- Test infrastructure provides bounded parallelism, identity-bound resume, evidence reuse, candidate bundles, impact analysis, process-tree snapshots and targeted incremental mutation. Performance reports use frozen calibration and current toolchain identity only.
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
| 0.0.52 M0 | [M0 record](TC-M0基线记录-0.0.52.md), [PhaseSpec](../plans/TC-PhaseSpec-0.0.52.json), [development test plan](../plans/TC开发计划-0.0.52.md), [PhaseSpec schema](schemas/frontend-memory-phase-spec.schema.json), [fixture manifest schema](schemas/frontend-memory-fixture-manifest.schema.json), [frontend memory report schema](schemas/frontend-memory-report.schema.json), [G16 evidence schema](schemas/g16-evidence.schema.json) |
| 0.0.52 M1 | [M1 record](TC-M1记录-0.0.52.md), `frontend.memory_unit`, `frontend.memory_baseline`, `frontend.memory_preflight_fd`, `adversarial.frontend_memory`, `adversarial.mutation` |
| 0.0.52 M2 | [M2 record](TC-M2记录-0.0.52.md), `frontend.memory_di`, `frontend.memory_di_w32`, `frontend.memory_baseline`, `oom.unit`, `contract.unit`, `adversarial.frontend_memory`, `adversarial.mutation` |
| 0.0.52 M3 | [M3 record](TC-M3记录-0.0.52.md), `frontend.memory_lifecycle`, `frontend.memory_baseline`, `oom.unit`, `ct.unit`, `ir.unit`, `adversarial.frontend_memory_lifecycle`, `adversarial.mutation` |
| 0.0.52 G16a | [G16a record](TC-G16a门禁报告-0.0.52.md), `frontend.memory_baseline`, `frontend.memory_time`, `frontend.memory_reproducible`, `frontend.memory_stress`, `frontend.memory_di`, `frontend.memory_di_w32`, `frontend.memory_lifecycle`, `conformance.s10_long_branch`, `toolchain.frontend_memory_evidence`, `toolchain.frontend_memory_attestation`, full CTest, closeout, ASan/UBSan and the G16 evidence bundle |
| 0.0.52 G16b | [G16b record](TC-G16b门禁报告-0.0.52.md), FM-14/FM-15 Bfa/Bfb, M4 N/A, Bfb/FM-14 reproducible builds, `frontend.memory_stress`, G16b evidence/attestation and dual-bundle Release verification |
| 0.0.53 G16c M0 | [M0 record](TC-M0记录-0.0.53.md), [PhaseSpec](../plans/TC-PhaseSpec-0.0.53.json), [fixture manifest](../../tests/fixtures/frontend_performance/manifest.json), `tests/fixtures/frontend_performance/b0/`, `toolchain.frontend_performance_*`, `frontend.performance_*`, `adversarial.frontend_performance` |
| 0.0.53 G16c M1 | [M1 record](TC-M1记录-0.0.53.md), `frontend.performance_unit`, `sem.unit`, `ir.unit`, B1 `frontend.performance_*` reports, `adversarial.frontend_local_index` and `adversarial.frontend_performance` |
| 0.0.53 G16c M2 | [M2 record](TC-M2记录-0.0.53.md), `frontend.performance_unit`, `sem.unit`, `ct.unit`, `ir.unit`, B2 `frontend.performance_*` reports, `adversarial.frontend_member_index`, `adversarial.frontend_local_index` and `adversarial.frontend_performance` |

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
