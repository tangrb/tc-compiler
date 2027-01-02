# Contributing

Thanks for your interest in TC-Compiler. G0–G16c are PASS: the 0.0.46 clean-sheet
baseline, 0.0.47 toolchain/project model, 0.0.48 runtime modularization, 0.0.49 backend efficiency,
0.0.50 inline assembly/private intrinsics and 0.0.51 release orchestration and safety hardening are delivered.
Its [language standard](docs/standards/TC语言及编译器标准-0.0.50.md),
[inline assembly/runtime intrinsics design](docs/designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md)
and [development test plan](docs/plans/TC开发计划-0.0.50.md) are frozen; G14 passes and v0.0.50 is released.
Later version order is defined in the
[TC Development Goal Plan 0.0.51–0.0.61](docs/plans/TC开发目标规划-0.0.51-0.0.61.md). Delivered
scope and contracts remain in [TC开发调试工具链-0.0.47.md](docs/designs/TC开发调试工具链-0.0.47.md)
and [TC工程模型-0.0.47.md](docs/designs/TC工程模型-0.0.47.md).
The latest released branch is **`tc-0.0.52`**, with G16a/G16b PASS. The current
development branch is **`tc-0.0.54`**; G16c is PASS, the G17 M0 v2 contract is frozen and M0 v3 adds conditional compilation with rollback tag `gate-v0.0.53-g16c-corrective-4`.

Chinese: [CONTRIBUTING.md](CONTRIBUTING.md)

By participating you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.en.md) ([中文](CODE_OF_CONDUCT.md)). Report security issues privately per [SECURITY.en.md](SECURITY.en.md) ([中文](SECURITY.md)).

## What to contribute

- Regression, evidence and documentation maintenance for the released 0.0.50 inline assembly and hidden runtime intrinsics.
- Regression, evidence and documentation maintenance for the released 0.0.49.
- Release-process and Release-gate maintenance.
- 0.0.54/G17c conditional-compilation and G17d dynamic-memory product implementation, plus adversarial hardening, evidence and documentation consistency for M1a/G17a and M1b/G17b.
- Consistency maintenance for the 0.0.50 standard, design and test plan, plus ambiguity clarifications and diagnostic/platform-profile revisions for the delivered 0.0.46 standard.
- Native compiler design: IR, ABI, profiles, roadmap.
- `src/` frozen contracts, module boundaries and front-end interfaces.
- 32/64-bit semantics: `usize`/`isize`, `sizeof`, `bitcast`/`trunc`, layout, and target-dependent rules.

Not accepted:

- Restoring the historical implementation or a C host public library/embedding API.
- Compatibility patches based on old implementation behavior instead of the 0.0.46/0.0.50/0.0.54 standards.
- Large unrelated refactors.

## Documentation first

Language/semantic/diagnostic changes must first update the corresponding standard. Work on 0.0.50 follows the [TC Language and Compiler Specification 0.0.50](docs/standards/TC语言及编译器标准-0.0.50.md) as the sole normative authority, and work on 0.0.54 follows the [TC Language and Compiler Specification 0.0.54](docs/standards/TC语言及编译器标准-0.0.54.md); the delivered baseline remains the [0.0.46 standard](docs/standards/TC语言及编译器标准-0.0.46.md). Design documents, `src/CONTRACTS.md` and test plans must not add, relax or replace the standard. The intrinsics registry uses only TC core types; private helper signatures and calling conventions are implementation details, not ABI contracts. Architecture changes update the corresponding design document.
The delivered 0.0.47 scope follows the two 0.0.47 designs. The 0.0.48
[development test plan](docs/plans/TC开发计划-0.0.48.md) and
[runtime modularization design](docs/designs/TC运行时模块化设计-0.0.48.md) are frozen; later versions
follow the [TC Development Goal Plan 0.0.51–0.0.61](docs/plans/TC开发目标规划-0.0.51-0.0.61.md).
Design acceptance clauses are not evidence of current implementation.

## Branch and commits

- Latest released branch: `tc-0.0.52` with G16a/G16b PASS; current development branch: `tc-0.0.54`, with G16c PASS, the G17 M0 v2 contract frozen and rollback tag `gate-v0.0.53-g16c-corrective-4`.
- Follow the current commit-subject convention in [AGENTS.md](AGENTS.md).
- Do not commit `build/`, `.tmp/` or generated files.

## Build and test

```sh
python3 tests/run.py --preset fast
python3 tests/run.py --preset ci
# Full local verification
python3 tests/run.py --build-dir .tmp/build
# Evidence-producing full verification (core + gates + closeout)
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --shard-count 4 --all-shards --mode single \
  --test-jobs 4 --resume
python3 tests/closeout.py --build-dir .tmp/build
# macOS daily fast / full verification
python3 tests/run.py --preset macos-dev --parallel
# Optional Ninja + automatically discovered ccache/sccache
python3 tests/run.py --preset macos-dev-cache --parallel
python3 tests/run.py --preset macos-dev-full --parallel
```

Build requirements: Clang with strict C11 and GNU language extensions disabled,
CMake 3.16+, Python 3 and a POSIX 2008 environment. Before full validation, run
`bash .github/scripts/required-tools.sh`; it checks LLVM/QEMU/GDB tools and confirms
that inline-asm external-symbol stubs are tracked by git, failing immediately on omissions.
Optional acceleration dependencies: run `brew install ninja ccache` on macOS (or
`brew install ninja sccache`), or `sudo apt-get install ninja-build ccache` on Debian/Ubuntu.
`macos-dev-cache` uses Ninja and `TC_COMPILER_CACHE=AUTO`; formal evidence builds default to `OFF`,
and the cache accelerates compilation only, not test execution.
Host feature-test macros must stay
translation-unit local; `realpath` users define `_XOPEN_SOURCE=700`. The only
allowed compiler extensions are format attributes, frozen runtime section attributes and target-seam inline assembly;
checked arithmetic, bit length, wide integers, temporary-file publication and
disconnect handling use portable C11/POSIX implementations. Before adding a
compiler extension or platform-specific interface, update
[`src/CONTRACTS.md`](src/CONTRACTS.md#implementation-language-and-host-boundary).

The build produces the private `tc_core` library and `tc`/`tc-vm`/`tc-aot`.
Current capabilities, CLI, platforms and implementation limits are maintained in
[README.en.md](README.en.md); module ownership is in [src/README.md](src/README.md)
and [src/CONTRACTS.md](src/CONTRACTS.md). The `--syntax-only`/`--sem-only`/
`--static-only` modes are partial checks. A normal `tc-vm` runs the reference VM;
a normal `tc-aot` emits target assembly.

Test entry points, labels, evidence and measurement contracts are maintained in
[tests/README.md](tests/README.md). Long-running scripts support bounded `--jobs`
parallelism; mutation checks use targeted incremental builds; `TC_TEST_METRICS=1`
enables observational timing/subprocess counters. Time and RSS remain non-threshold
observations. Current infrastructure also includes performance-baseline toolchain binding,
review-evidence JSON/JUnit/worktree/output-identity integrity validation, build-tree
product-tool discovery, root-aware permission tests and deterministic LEX-fuzz sharding. Under root,
permission-negative children drop to `nobody`; a missing account or non-traversable fixture fails
closed instead of skipping. Common commands:

Test scheduling uses a versioned duration model, aggregate fixture children and identity-bound
resume. `adversarial.mutation` uses four isolated shards, `backend.perf` shares one environment
baseline, and `frontend.memory_baseline` uses twelve report entries. CPU-heavy tests request all
CPU slots; rebuild/long-branch tests share the `tc-heavy` lock.

Timing and cache observations:

```sh
python3 tests/tools/acceptance_report.py --report-dir .tmp/acceptance \
  --phase ctest --shard-count 4 --top 20 --check
ccache --show-stats   # or sccache --show-stats
```

`duration_s` is testcase time, `effective_duration_s` includes attributed fixtures, and
`shard_duration_s` is batch wall time. There is no end-to-end timer covering build, core, gates,
closeout and the static checklist; timing and cache-hit statistics remain observational.

`tests/run.py --parallel` defaults builds and fast CTest runs to at most four jobs.
`macos-dev-full` uses a separate build with two internal and two CTest jobs to avoid QEMU
contention. Override with `--jobs`/`--test-jobs` when needed.

```sh
# Fast regressions
ctest --test-dir .tmp/build -L '^fast$' -j 4 --output-on-failure
# PR impact analysis (infrastructure or shared-contract changes select the full suite)
python3 tests/tools/test_impact.py --base <base-sha> --head HEAD --build-dir .tmp/build
# Local staged, unstaged and untracked changes
python3 tests/tools/test_impact.py --worktree --build-dir .tmp/build
# Adversarial tests (fast and slow entries)
ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure
# Harness concurrent stress regression
ctest --test-dir .tmp/build -R '^harness\.selftest_stress$' --output-on-failure
# Project, debugger and release regressions
ctest --test-dir .tmp/build -R '^project\.|^linemap\.|^p4a\.|^toolchain\.(debug_elf|g11_evidence|diag_json|presets|reduce|performance_baseline)|^determinism\.s1_runner$|^t[124]\.|^gdb_|^vm\.gdb\.|^release\.(layout|t6_repro|s10_audit|audit_selftest)' --output-on-failure
# S1 determinism shard feedback (not a replacement for determinism.s1)
python3 tests/determinism/s1_determinism.py .tmp/build/src/driver/tc-vm \
  .tmp/build/tc_adapter.py tests/conformance .tmp/determinism-shard \
  --phase repeated --shard-index 0 --shard-count 8
# Run a direct script with the CMake-configured toolchain environment
python3 tests/run.py --build-dir .tmp/build --exec -- \
  python3 tests/tools/s9_capacity_report.py --check
# Complete closeout gates (2 automation gates + 51 closing checks; 48 reuse CTest evidence)
python3 tests/closeout.py --build-dir .tmp/build
```

Every implementation assesses and updates `tests/adversarial/` coverage. PRs run fast/impacted
adversarial tests; candidates and branch closeout run the full adversarial suite and a
`review-tc-code` self-review. Review primarily targets C/H implementation under `src/**/*.c`
and `src/**/*.h`; Python files are supporting test, evidence and toolchain code. Candidate/closeout
runs the diff/adversarial gates and 51 closing checks automatically, reusing identity-matching
acceptance evidence: 48 duplicate CTest checks are not rerun and three independent audits run in
parallel. CI/ASan/Release and the PR template expose the same obligations at their respective layers.

Subdirectory READMEs follow “purpose and scope → quick start → layout and entry points →
contracts and rules → validation and evidence → references”. Link capability lists and test
counts to the root README, `src/CONTRACTS.md` and `tests/README.md` instead of duplicating them.

The default build registers 204 tests (108 fast), and the statistics build registers 233 tests. There are 2 automation gates and 51 closing checks. G0–G16c PASS and v0.0.52 is released. The active G16c rollback tag is `gate-v0.0.53-g16c-corrective-4`.
Source size is managed by `toolchain.source_size`: new C/H files above 2,500 lines or 120 KiB fail, and files above 1,500 lines or 80 KiB warn. The allowlist is empty. SEM, IRGen, the project test runner, AOT driver, three backend emitters and the GDBstub are split by responsibility.
Version 0.0.54/G17 M0 v2 is frozen, and M0 v3 adds conditional compilation and is frozen again. M1a/G17a, M1b/G17b and M2/G17c are closed. M1b/G17b implements enum SYN/SEM/CT/IR lowering, four diagnostics and six focused suites; independent Oracles, `G17-MUT-14`–`G17-MUT-18`, full local CTest, closeout and the full adversarial suite pass. Expanded adversarial coverage includes all underlying types, literal/const_expr boundaries, hash collisions, cross-module CT start order, exact diagnostics, comparison/switch/sizeof edges and four-profile AOT ABI boundaries. Annotated gate tag `gate-v0.0.54-g17b-r2` is created; signed CI evidence passes and the catalog records G17b as passed. M2/G17c implements the condition environment, Token selection, conditional imports, entry points and four diagnostics; the independent Oracle and `G17-MUT-19`–`G17-MUT-24` pass. Annotated gate tag `gate-v0.0.54-g17c` is created; signed CI evidence passes and the catalog records G17c as passed. `toolchain.g17_contract`, `g17_evidence.py` and `gate_evidence.py` validate the frozen contracts and evidence semantics. M3–M5/G17d dynamic memory is frozen but not implemented; the 0.0.54 diagnostic table contains 95 codes.
PRs run fast/impacted tests with single-batch CTest for full fallback. Pushes/`workflow_dispatch` run the complete Linux core/gates/closeout matrix on a Release statistics build; pushes also run the privileged GDB peer gate, while macOS runs parallel fast tests, representative AOT smoke tests and isolated long-branch evidence. Linux core excludes the macOS-B0-toolchain-bound `frontend.memory_time`, and ASan core excludes `frontend.memory_reproducible` and `frontend.performance_time`, which require non-sanitizer companion/candidate builds. macOS build, host, long-branch evidence and G16 preparation share one job to avoid repeated hosted-runner acquisition; `frontend.memory_time` produces isolated acceptance evidence on macOS, and Linux validates it against the macOS build artifact before assembling, attesting and uploading the final bundle. `conformance.s10_long_branch` log/JUnit evidence is included in the signed G16a/G16b bundles and rerun independently by Release.
Release-workflow changes must preserve automatic/manual tag commit/tag binding, catalog gate evidence references, candidate/ASan bundles, measurement host reports and signed G11 evidence, SHA-pinned actions, read-only default permissions, and bans on `pull_request_target` and fail-open steps, and must pass `adversarial.release_workflow` and `release.s10_audit`.
AOT differential/toolchain tests need `clang`, `llvm-ar`, `llvm-nm`, `ld.lld`,
`qemu-system-aarch64`, `qemu-system-arm` and `qemu-system-riscv32`; P4a also needs
`llvm-dwarfdump`, and T2/T3 need `gdb`. Full dependencies and the
`-DTC_ENABLE_AOT_TESTS=OFF` boundary are documented in the README.

## Releases

Formal releases must follow the [TC release process](docs/process/TC发布流程.md). Core requirements:

- Branch CI, ASan, signed G11 evidence, tag and Release bind the same final candidate commit.
- Automatic Release uses the workflow on `master` through `workflow_run`, so `master` must be fast-forwarded to the final candidate before tagging.
- Evidence from the independent `GDB Evidence` workflow must bind the final commit and release branch.
- Candidate bundles must depend on the macOS `test-host` job; Release Evidence dispatches candidate CI/ASan, and the Release gate verifies signed Release Evidence and rejects duplicate releases.
- Release Evidence, Release Gate, both platform builds, layout verification and Publish must all succeed before closing the gate; release tags do not rerun full CI/ASan.
- Published tags must not move; moving an unpublished tag requires explicit confirmation.

## Issues

Please search existing issues and documents first. Include:

- target document and section (standard/design);
- expected rule vs current text;
- for 32/64 issues, the word size and an example;
- a minimal TC snippet if it clarifies semantics (reproducible with `--static-only`).

## Pull requests

1. Branch from `master` or the current development branch with a short-lived branch.
2. Keep the change minimal; avoid unrelated formatting.
3. Check internal links and `§` references.
4. Update [CHANGELOG.md](CHANGELOG.md) / [CHANGELOG.en.md](CHANGELOG.en.md) for user-visible changes.
5. Assess and update adversarial coverage: run fast/impacted adversarial tests for PRs, the full suite for candidates and branch closeout, and complete the `review-tc-code` self-review.
6. For a stage/branch wrap-up, follow the "wrap-up" checklist in [AGENTS.md](AGENTS.md); `tests/closeout.py` runs the diff/adversarial gates and 51 closing checks automatically.
7. For agent-assisted work, use the skills and `/closeout` prompt indexed in [StepCode project resources](.stepcode/README.md); [AGENTS.md](AGENTS.md) remains the project rule source.
