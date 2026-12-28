# Adversarial tests

This directory contains independent, fail-closed checks that complement the
conformance and differential suites. Expectations come from the 0.0.46/0.0.50
standards, the published ABI rules or repository workflow contracts; they are
never copied from compiler output.

## Quick start

```sh
# All registered adversarial entries
ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure

# Run one script with the CMake-configured toolchain environment
python3 tests/run.py --build-dir .tmp/build --exec -- \
  python3 tests/adversarial/semantics_oracle.py .tmp/build/src/driver/tc-vm
```

Nineteen entries are `fast`; `adversarial.backend_efficiency_m2`,
`adversarial.backend_efficiency_m4`, `adversarial.mutation`,
`adversarial.inline_asm`, `adversarial.runtime_layout` and
`adversarial.frontend_performance` are `slow`. The mutation
and layout entries build private repository copies under `.tmp/`.
The `adversarial.*` selection also runs `toolchain.frontend_performance_fixtures`
as fixture setup, so a complete run reports 26 tests for 25 adversarial entries.

## Mandatory development flow

Every implementation follows this sequence without a separate reminder:

1. Assess the changed contracts and add or update focused negative cases under
   `tests/adversarial/`; semantic, runtime, backend, toolchain, identity, ABI and
   release-gate changes cannot be marked N/A.
2. Run fast/impacted adversarial tests for PRs and the complete adversarial suite
   for candidates and branch closeout:
   `ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure`.
3. Perform the `review-tc-code` diff review with `src/**/*.c` and `src/**/*.h`
   implementation code as the primary target; Python files are supporting test,
   evidence and toolchain code unless explicitly changed. Fix findings and rerun
   affected gates.
4. Run `python3 tests/closeout.py --build-dir .tmp/build` for candidates and branch
   closeout. It verifies and reuses identity-matching acceptance evidence, runs
   `git diff --check HEAD` and the full adversarial suite when required, and keeps
   51 closing obligations: 48 reuse CTest evidence and three independent audits run
   in parallel. Use `--phase static` after gates or `--no-reuse-gates` for raw paths.

CI, ASan, Release and the pull-request template expose the same adversarial and
review obligations at PR, candidate and release layers.

## Entry points

| CTest entry | Script | Focus | Labels |
| --- | --- | --- | --- |
| `adversarial.semantics_oracle` | `semantics_oracle.py` | Independent integer/float arithmetic, formatting and input models | `unit`, `fast` |
| `adversarial.diagnostics` | `diagnostic_adversary.py` | First-diagnostic priority and exact positions | `conformance`, `fast` |
| `adversarial.pointer_state` | `pointer_state_adversary.py` | Null/live/one-past/dangling permission matrix | `conformance`, `fast` |
| `adversarial.frontend_local_index` | `frontend_local_index_adversary.py` | 11 fixed SEM/IRGen local-index adversaries covering visibility, duplicates, parameters, forced hash collision/growth, statement-map chains and W32/W64 IR identity | `toolchain`, `fast` |
| `adversarial.frontend_member_index` | `frontend_member_index_adversary.py` | 34 fixed member/field/CT/IR/label adversaries covering duplicates, unknown/readonly fields, field order, private cross-module access, multi-module const/static/function identity, CT local shadowing and reference chains, label/block identity, empty modules and forced member/field/CT-local/label hash collision/growth | `toolchain`, `fast` |
| `adversarial.filesystem` | `filesystem_adversary.py` | Output aliases, hardlinks, symlinks, FIFOs, stdio mixing and AOT workspace replacement fail-closed behavior | `toolchain`, `fast` |
| `adversarial.security_hardening` | `security_hardening.py` | Huge-layout fail-closed behavior, import/diagnostic budgets, linear name checks, binary sidecar limit, test-runner root/entry type fail-closed behavior, same-UID/GID GDB access and privileged cross-user rejection | `toolchain`, `fast` |
| `adversarial.release_workflow` | `release_workflow_adversary.py` | Release gate structure, exact annotated gate-tag/evidence-commit binding, default read-only token permissions, isolated long-branch evidence wiring, dual G16a/G16b bundle download and attestation, direct tag lookup, manual-only draft recovery, bounded tag CI/ASan wait, macOS host dependency, duplicate-release protection, CI/ASan build-artifact reuse, correctness/evidence lane completeness, matrix shard completeness, aggregate failure closure, closeout evidence reuse, shell syntax, review-evidence JSON/JUnit/worktree/output-identity integrity, toolchain fail-closed behavior and negative mutations | `toolchain`, `fast` |
| `adversarial.runtime_size` | `runtime_size_adversary.py` | Fixture, ELF, archive-closure and arena-tool failure closure | `toolchain`, `fast` |
| `adversarial.inline_asm_gate` | `inline_asm_gate_adversary.py` | 0.0.50 fixture contract/selector/profile/execution-mode/allowlist semantics, descriptor, diagnostic-position, stdout/termination and coverage failure closure | `toolchain`, `fast` |
| `adversarial.inline_asm_m0b` | `inline_asm_m0b_adversary.py` | M0b B0 identity/report/baseline drift, CTest WILL_FAIL registration, sidecar identity and expected old-implementation failure reasons | `toolchain`, `fast` |
| `adversarial.inline_asm` | `inline_asm_backend.py --mode adversarial` | Three-backend raw-asm execution, clobber/ABI, large-offset writeback, object-symbol audit, DWARF and cross-root determinism negatives | `toolchain`, `aot`, `slow` |
| `adversarial.backend_efficiency_m0a` | `backend_efficiency_m0a_adversary.py` | M0a manifest identity/path traversal, Trace/ELF parsing and report-contract failure closure | `toolchain`, `fast` |
| `adversarial.backend_efficiency_m0b` | `backend_efficiency_m0b_adversary.py` | M0b fixture assertion vocabulary and B0 report/profile/artifact/count failure closure | `toolchain`, `fast` |
| `adversarial.backend_efficiency_m1` | `backend_efficiency_m1_adversary.py` | M1 assembly shape, fixture assertions and B1 repeat/threshold/size failure closure | `toolchain`, `fast` |
| `adversarial.backend_efficiency_m2` | `backend_efficiency_m2_adversary.py` | B2 provenance/trace failure closure and four-profile depth-`D` null/non-null/direct trap priority | `toolchain`, `aot`, `slow` |
| `adversarial.backend_efficiency_m3` | `backend_efficiency_m3_adversary.py` | M3 native FP shape, ARM32 F64 software fallback, FP-state restore and B3 repeat/threshold/size failure closure | `toolchain`, `fast` |
| `adversarial.backend_efficiency_m4` | `backend_efficiency_m4_adversary.py` | Bf evidence, report schema/CLI/publication failure closure, debug artifact invariance and O0/O2 determinism | `toolchain`, `aot`, `slow` |
| `adversarial.harness_timeout` | `harness_timeout_adversary.py` | Deadline clamping, bounded cleanup, cleanup-result precedence, snapshot failure, PID reuse and cached libproc binding | `toolchain`, `fast` |
| `adversarial.acceptance` | `acceptance_adversary.py` | Missing/duplicate shards, SKIP/disabled, identity mismatch, evidence tampering/path traversal and failed/incomplete resume rejection | `toolchain`, `fast` |
| `adversarial.frontend_memory` | `frontend_memory_adversary.py` | PhaseSpec/fixture/report/evidence drift, evidence-root symlink escape, profile/freeze identity, allocation/struct-size thresholds, RSS separation, G16b Bfb reports, M4 not-applicable decisions, typed stress/reproducible/ASan/long-branch evidence, closeout log/JUnit, exact rollback-tag binding and conditional-item failure closure | `toolchain`, `fast` |
| `adversarial.frontend_memory_lifecycle` | `frontend_memory_lifecycle_adversary.py` | 50 independent M3 rounds covering retained lookup, CT/IR ownership, raw-asm aux, field/switch graphs, diamond imports, scratch release, diagnostics and W32/W64/four-profile determinism | `toolchain`, `fast` |
| `adversarial.frontend_performance` | `frontend_performance_adversary.py` | G16c report totals/profile, saturated counters, fixture hash drift, missing fixtures, empty/over-limit thresholds, reproducible baseline drift, observational aggregate drift, threshold identity drift, boundary sentinel drift and wrong fixture identity | `toolchain`, `slow` |
| `adversarial.mutation` | `mutation_test.py` | Source mutation kills for diagnostics, semantics, ABI, pointers, input, frame/call priority, three-backend FP-state save/restore, frontend scratch/vector/string contracts, cross-block DI order, statistics aliases/atomic publication, raw-asm preflight state, retained index, SEM/IRGen local indexes, statement-to-local mapping, CT/IR ownership, scratch/ParseArena release, arena older-block preservation, strict time mode/iteration drift, candidate-bound reproducibility, copy/vector telemetry, evidence time sampling, report contracts and stage evidence | `toolchain`, `slow` |
| `adversarial.runtime_layout` | `runtime_layout_adversary.py` | M1–M4 4 KiB/GC/root/ICF/no-relax, module/helper/section/BSS/arena contracts, final size gates, malformed evidence, internal-error channel and 44 negative mutants | `toolchain`, `aot`, `slow` |

## Coverage snapshot

The current suite covers:

- 29 independent semantics/input groups;
- 14 diagnostic priority/position cases;
- 18 pointer-state cases;
- 11 fixed local-index product adversaries covering visibility, duplicates, parameters, forced hash collision/growth, statement-map chains and W32/W64 IR identity;
- 34 fixed member/field/CT/IR/label product adversaries covering duplicate/unknown/readonly names, field order, private cross-module access, multi-module const/static/function identity, CT local shadowing and reference chains, label/block identity, empty modules and forced member/field/CT-local/label hash collision/growth;
- 50 filesystem identity/publication checks, including AOT workspace replacement fail-closed behavior;
- security-hardening checks covering layout overflow, import/diagnostic budgets, 100k-member/20k-label scale, binary sidecars, test-runner root/entry types and GDB peer access;
- 421 release-workflow structure/mutation/shell checks, including exact gate-tag commit binding, default read-only token permissions, isolated long-branch evidence wiring, dual G16a/G16b bundle download and attestation, PhaseSpec-driven conditional N/A records, direct tag lookup and fail-closed errors, manual-only draft recovery, tag CI/ASan waiting, parallel macOS host smoke, a single macOS build/host/long-branch/G16-preparation job to avoid hosted-runner capacity cancellation, Linux G16 finalization, Release Linux statistics builds, platform-specific frontend-memory evidence boundaries, isolated macOS time-test acceptance evidence, G16 preparation/finalization separation and signing, duplicate-release protection, CI/ASan verified build-artifact reuse, fixed evidence lanes, matrix shard completeness, wall-clock budgets, aggregate failure closure and closeout evidence reuse, plus review-evidence schema/JUnit/worktree/output-identity integrity and toolchain fail-closed checks;
- 49 tool fail-closed checks and 20 backend-efficiency manifest/Trace/ELF/report checks;
- 21 inline-asm gate negatives, 20 B0 identity/report/baseline negatives, 8 registration checks and 1 sidecar-identity negative;
- 113 frozen raw-asm frontend subcases plus 37 expanded samples covering diagnostic positions, contextual keywords, managed-label duplicate/forward references, placeholders, clobbers, DI and asm-header continuation;
- 51 valid raw-asm IR fixtures plus field-subobject, signed-immediate, 256-label scale, invalid-aux and determinism checks;
- three-backend execution, clobber/ABI, large-offset input/writeback, unaligned RISC-V operands, private allowlist, debug/non-debug code identity and cross-root determinism;
- literal-pool external-symbol, mapping-symbol, comment/string, same-section multi-range, cross-section and out-of-range relocation negatives;
- B0/B1/B2/B3/Bf evidence, four-profile depth-`D` trap priority, nested checked frames, floating-point state and report/CLI publication failure closure;
- 118 link-layout/module/runtime-buffer/final-size fail-closed checks;
- 21 harness deadline/cleanup/process-identity/libproc fail-closed checks;
- 22 acceptance state/evidence, bundle and impact-analysis fail-closed checks;
- 82 frontend-memory contract/evidence fail-closed checks, including G16b Bfb reports, M4 not-applicable decisions, exact rollback-tag binding, isolated macOS time-test acceptance identity, typed stress/reproducible/ASan/long-branch evidence, G16b supplemental semantic validation, artifact shape, sanitizer report sampling, time sampling and closeout log/JUnit validation;
- 96 critical source/evidence mutants and 44 layout mutants, all of which must be killed;
- 2 target fault injections validate the `TC-INTERNAL`/71 and OOM/`TC_RE_IO` channels.

Counts are maintained in the individual scripts and summarized here only for
navigation. The authoritative test index is [tests/README.md](../README.md).

The 0.0.53/G16c entries `adversarial.frontend_performance`,
`adversarial.frontend_local_index` and `adversarial.frontend_member_index` are registered.
M1 coverage includes product-level local-index adversaries and three source mutants for SEM
visibility, statement mapping and IRGen index omission. M2 adds 34 product-level member/field/
CT/IR/label adversaries and fourteen source mutants; all 96 registered source/evidence mutants
are killed. The PhaseSpec `G16c-MUT-01`–`G16c-MUT-16` formal evidence remains M3/M4 work; see the
[G16c acceptance plan](../../docs/plans/TC-G16c验收方案-0.0.53.md).

## Mutation build strategy

`adversarial.mutation`, `adversarial.runtime_layout` and the ABI mutation audit
reuse a private build tree. They delete the affected object, `libtc_core.a` and
target binary, rebuild only the required target, and verify that the mutant
binary or staged linker script changed before applying the kill criterion. A
stale artifact is a test failure, never a killed mutant.

## Oracle and failure policy

- A skipped, timed out or crashed adversarial case is a failure.
- VM/AOT agreement is not an independent oracle. These tests use Python models,
  explicit standard-derived tables or negative workflow mutations.
- Temporary files and mutation builds stay under the repository `.tmp/`.
- Timing and memory are observations only unless a test explicitly checks a
  documented implementation limit.
- Source mutation runs in a private copy and must kill every registered mutant;
  a survivor is a test gap or an equivalent mutant, not a pass.

## References

- [Testing guide](../README.md)
- [0.0.46 language standard](../../docs/standards/TC语言及编译器标准-0.0.46.md)
- [0.0.50 language standard](../../docs/standards/TC语言及编译器标准-0.0.50.md)
- [ABI rule matrix](../conformance/abi/README.md)
- [Release audit](../tools/s10_release_audit.py)
