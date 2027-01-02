# Adversarial tests

This directory contains independent, fail-closed checks that complement the
conformance and differential suites. Expectations come from the 0.0.46/0.0.50
standards, the published ABI rules or repository workflow contracts; they are
never copied from compiler output.

## Quick start

```sh
# All registered adversarial entries
ctest --test-dir .tmp/build -R '^adversarial\.' -j 4 --output-on-failure

# Run one script with the CMake-configured toolchain environment
python3 tests/run.py --build-dir .tmp/build --exec -- \
  python3 tests/adversarial/semantics_oracle.py .tmp/build/src/driver/tc-vm
```

Entries are labeled `fast` or `slow`; mutation and layout entries build private
repository copies under `.tmp/`. `adversarial.mutation` keeps a parent aggregate
and four deterministic mutant shards registered as fixture setup. The
`adversarial.*` selection also runs required toolchain fixture setup. Current
registration counts are maintained in [tests/README.md](../README.md).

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
| `adversarial.frontend_local_index` | `frontend_local_index_adversary.py` | SEM/IRGen local-index visibility, duplicates, parameters, forced hash collision/growth, statement-map chains and W32/W64 IR identity | `toolchain`, `fast` |
| `adversarial.frontend_member_index` | `frontend_member_index_adversary.py` | Member/field/CT/IR/label identity, duplicates, unknown/readonly fields, field order, cross-module access, CT shadowing, label/block identity and forced hash collision/growth | `toolchain`, `fast` |
| `adversarial.frontend_source_file` | `frontend_source_file_adversary.py` | Duplicate references, forced FNV-1a collision chains and growth, 257-file dynamic growth, four-profile first-observation order, trap/location references, cross-root and object determinism, special display-name escaping and independent order-mutation rejection | `toolchain`, `aot`, `slow` |
| `adversarial.module_path` | `module_path_adversary.py` | G17a source-root order/budgets, canonical and hardlink identity, shared static storage, alias duplicates, longest prefixes, reserved `std`, final-symlink fail-closed behavior, v1 lazy compatibility, AOT nested-input aliases, per-test `tc --test` isolation and first-match prescan, plus formal source mutations | `toolchain`, `slow` |
| `adversarial.enum` | `enum_adversary.py` | All underlying types and sign/suffix/range boundaries, const_expr failures, forced value-hash collisions, cross-module CT start order, exact diagnostic positions, nominal/visibility rules, comparison/switch/sizeof edges, four-profile AOT ABI boundaries and formal `G17-MUT-14`–`G17-MUT-18` source mutations | `toolchain`, `aot`, `slow` |
| `adversarial.conditional` | `conditional_adversary.py` | G17c directive/raw-asm boundaries, inactive charset and first-diagnostic ordering, expression/group depth, condition-set limits, host/cwd/optimization isolation, SEM/CT suppression, module-order propagation, nested AOT prescan aliases and formal `G17-MUT-19`–`G17-MUT-24` source mutations | `toolchain`, `aot`, `slow` |
| `adversarial.filesystem` | `filesystem_adversary.py` | Output aliases, hardlinks, symlinks, FIFOs, stdio mixing and AOT workspace replacement fail-closed behavior | `toolchain`, `fast` |
| `adversarial.security_hardening` | `security_hardening.py` | Huge-layout fail-closed behavior, import/diagnostic budgets, linear name checks, binary sidecar limit, test-runner root/entry type fail-closed behavior, same-UID/GID GDB access and privileged cross-user rejection | `toolchain`, `fast` |
| `adversarial.release_workflow` | `release_workflow_adversary.py` | Release catalog/train identity, arbitrary phase-tag rejection, annotated gate-tag/evidence-commit binding, catalog gate-evidence dispatch, G17a/G17b/G17c evidence workflow structure and negative mutations, conditional gate/item N/A and completed records, Release Evidence-triggered tag creation, final evidence query/download/attestation, candidate ref/run identity, clean no-tags clone remote fetch, default read-only token permissions, isolated long-branch evidence wiring, direct tag lookup, manual-only draft recovery, no tag-matrix rerun, macOS host dependency and measurement identity, duplicate-release protection, CI/ASan build-artifact reuse, correctness/evidence lane completeness, matrix shard completeness, aggregate failure closure, closeout evidence reuse, shell syntax, review-evidence JSON/JUnit/worktree/output-identity integrity, toolchain fail-closed behavior and negative mutations | `toolchain`, `fast` |
| `adversarial.runtime_size` | `runtime_size_adversary.py` | Fixture, ELF, archive-closure and arena-tool failure closure | `toolchain`, `fast` |
| `adversarial.inline_asm_gate` | `inline_asm_gate_adversary.py` | 0.0.50 fixture contract/selector/profile/execution-mode/allowlist semantics, descriptor, diagnostic-position, stdout/termination and coverage failure closure | `toolchain`, `fast` |
| `adversarial.inline_asm_m0b` | `inline_asm_m0b_adversary.py` | B0 identity/report/baseline drift, CTest WILL_FAIL registration, sidecar identity and expected rejection reasons | `toolchain`, `fast` |
| `adversarial.inline_asm` | `inline_asm_backend.py --mode adversarial` | Three-backend raw-asm execution, clobber/ABI, large-offset writeback, object-symbol audit, DWARF and cross-root determinism negatives | `toolchain`, `aot`, `slow` |
| `adversarial.backend_efficiency_m0a` | `backend_efficiency_m0a_adversary.py` | Manifest identity/path traversal, Trace/ELF parsing and report-contract failure closure | `toolchain`, `fast` |
| `adversarial.backend_efficiency_m0b` | `backend_efficiency_m0b_adversary.py` | Fixture assertion vocabulary and B0 report/profile/artifact/count failure closure | `toolchain`, `fast` |
| `adversarial.backend_efficiency_m1` | `backend_efficiency_m1_adversary.py` | Assembly shape, fixture assertions and B1 repeat/threshold/size failure closure | `toolchain`, `fast` |
| `adversarial.backend_efficiency_m2` | `backend_efficiency_m2_adversary.py` | B2 provenance/trace failure closure and four-profile depth-`D` null/non-null/direct trap priority | `toolchain`, `aot`, `slow` |
| `adversarial.backend_efficiency_m3` | `backend_efficiency_m3_adversary.py` | Native FP shape, ARM32 F64 software fallback, FP-state restore and B3 repeat/threshold/size failure closure | `toolchain`, `fast` |
| `adversarial.backend_efficiency_m4` | `backend_efficiency_m4_adversary.py` | Bf evidence, report schema/CLI/publication failure closure, debug artifact invariance and O0/O2 determinism | `toolchain`, `aot`, `slow` |
| `adversarial.harness_timeout` | `harness_timeout_adversary.py` | Deadline clamping, bounded cleanup, cleanup-result precedence, snapshot failure, PID reuse and cached libproc binding | `toolchain`, `fast` |
| `adversarial.acceptance` | `acceptance_adversary.py` | Missing/duplicate shards, SKIP/disabled, identity mismatch, evidence tampering/path traversal and failed/incomplete resume rejection | `toolchain`, `fast` |
| `adversarial.frontend_memory` | `frontend_memory_adversary.py` | PhaseSpec/fixture/report/evidence drift, evidence-root symlink escape, profile/freeze identity, allocation/struct-size thresholds, RSS separation, G16b Bfb reports, M4 not-applicable decisions, typed stress/reproducible/ASan/long-branch evidence, closeout log/JUnit, exact rollback-tag binding and conditional-item failure closure | `toolchain`, `fast` |
| `adversarial.frontend_memory_lifecycle` | `frontend_memory_lifecycle_adversary.py` | Retained lookup, CT/IR ownership, raw-asm aux, field/switch graphs, diamond imports, scratch release, diagnostics and W32/W64/four-profile determinism | `toolchain`, `fast` |
| `adversarial.frontend_performance` | `frontend_performance_adversary.py` | G16c report totals/profile, saturated counters, fixture hash drift, missing fixtures, empty/over-limit thresholds, reproducible baseline drift, observational aggregate drift, threshold identity drift, boundary sentinel drift and wrong fixture identity | `toolchain`, `slow` |
| `adversarial.mutation` | `mutation_test.py` | Source mutation kills for diagnostics, semantics, ABI, pointers, input, frame/call priority, three-backend FP-state save/restore, frontend scratch/vector/string contracts, cross-block DI order, statistics aliases/atomic publication, raw-asm preflight state, retained index, SEM/IRGen local indexes, statement-to-local mapping, CT/IR ownership, scratch/ParseArena release, arena older-block preservation, strict time mode/iteration drift, candidate-bound reproducibility, copy/vector telemetry, evidence time sampling, report contracts and stage evidence | `toolchain`, `slow` |
| `adversarial.mutation_sharding` | `mutation_test.py --selftest` | Exact mutant partition, missing/duplicate aggregate rejection and shard selector validation | `toolchain`, `fast` |
| `adversarial.test_speedup` | `test_speedup_adversary.py` | Mutation/profile/report sharding, fixture de-duplication, duration-model identity, worktree impact selection, resource policy, compiler-cache fail-closed behavior and exclusion of cache launchers from the semantic toolchain manifest | `toolchain`, `fast` |
| `adversarial.runtime_layout` | `runtime_layout_adversary.py` | 4 KiB/GC/root/ICF/no-relax, module/helper/section/BSS/arena contracts, final size gates, malformed evidence, internal-error channel and negative mutants | `toolchain`, `aot`, `slow` |

## Coverage

The suite covers independent semantics/input models, diagnostic and pointer-state
oracles, frontend local/member/source-file indexes, filesystem identity and output
publication, implementation resource limits, release-workflow and evidence integrity,
runtime size/layout, inline assembly, backend efficiency, harness cleanup, acceptance
resume and source/evidence mutation. Inline-asm coverage includes frozen raw-asm
frontend subcases and expanded samples. Release-workflow coverage includes
structure/mutation/shell checks for release-catalog identity, gate identity, final
Release Evidence, permissions, evidence wiring, bundles, shards, signing and
fail-closed behavior, including G16c host acceptance, evidence-bundle attestation,
R2 cross-version gate-tag validation and clean no-tags clone recovery from remote refs.

The G16c entries cover local-index visibility and mapping, member/field/CT/IR/label
identity, dynamic AOT source-file ordering and determinism, and performance-report
integrity. Formal `G16c-MUT-01`–`G16c-MUT-16` evidence is registered and passing; see the
[G16c acceptance plan](../../docs/plans/TC-G16c验收方案-0.0.53.md).

The G17a module-path entry combines executable VM/AOT/project attacks with formal
source mutations. It checks that package identity is keyed by bound directory entries
rather than import spelling, that hardlink dirents remain distinct while symlink aliases
merge, that static storage is shared only by one module instance, and that observed
candidates never fall back.
It also exercises v1 compatibility without an implicit source root, shared root budgets,
reserved `std` handling, AOT nested-import output aliases, and `tc --test` preflight
isolation between tests and include roots.

The G17b enum entry checks all eight underlying types, literal sign/suffix/range
layering, const_expr failure attribution, forced hash-collision chains, the
signed `-1` auto-increment boundary, cross-module CT start order, exact primary
and related diagnostic positions, nominal/visibility rules, comparison/switch/
sizeof edges and all underlying bit patterns. Its AOT surface adds signed and
64-bit ABI boundaries plus unnamed-value switch mapping on all four profiles,
with repeated-assembly determinism. The five formal mutants must all be killed;
evidence is written beneath `.tmp/g17b-mutations/`.

The G17c conditional entry checks exact raw-asm termination (`end /// comment` is
not a terminator), inactive-branch charset versus directive diagnostic ordering,
64/65 expression and group depth, 256/257 condition-set boundaries, long names,
host/cwd/optimization isolation, inactive SEM/CT suppression, selected duplicate
declarations, condition propagation through imports, root/import diagnostic order
and nested AOT pre-scan alias protection. The six formal mutants must all be
killed; evidence is written beneath `.tmp/g17c-mutations/`.

## Mutation build strategy

`adversarial.mutation`, `adversarial.runtime_layout`, `adversarial.enum`,
`adversarial.module_path`, `adversarial.conditional` and the ABI mutation audit
reuse a private build tree.
They delete the affected object, `libtc_core.a` and
target binary, rebuild only the required target, and verify that the mutant
binary or staged linker script changed before applying the kill criterion. A
stale artifact is a test failure, never a killed mutant.
`adversarial.mutation` partitions its 96 mutants by target across four private
repositories/build trees. The parent aggregate requires every shard and rejects
missing, duplicate, mismatched or non-killing records before publishing the JSONL.

## Scheduling and isolation

- CPU-heavy adversarial entries request all CTest CPU slots, preventing nested
  over-subscription without globally serializing unrelated tests.
- Rebuild and long-branch entries share the `tc-heavy` resource lock.
- Observational timing entries remain `RUN_SERIAL`; functional entries use
  isolated work directories and may run concurrently.
- Acceptance treats aggregate parents and their fixture children as one logical
  obligation, so shard setup is not scheduled twice.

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
