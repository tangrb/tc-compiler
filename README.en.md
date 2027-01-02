# TC-Compiler

The TC compiler translates TC source code into reference VM instructions or target machine code.
The language is a typed three-address/pseudo-assembly format with a deterministic execution model,
explicit observable behavior, 32/64-bit profiles, and native AArch64, ARM32 and RISC-V32 backends.

## Project status

| Item | Current status |
| ---- | -------------- |
| Language version | `0.0.54` |
| Contract version | `3` |
| Toolchain version | `0.0.54` |
| Delivered scope | Compiler, reference VM, three AOT backends, project model, development/debugging toolchain, modular runtime, backend efficiency fast paths, 0.0.50 AOT-only raw asm and private runtime intrinsics, 0.0.51 release orchestration and safety hardening, 0.0.52 core frontend-memory optimization with G16a/G16b evidence/security hardening, 0.0.54 M1a source roots/packages and dotted module paths, M1b minimal enums, M2 conditional compilation with expanded adversarial hardening, source modularization and the source-size gate |
| Gates | G0–G15 PASS; G16a/G16b/G16c PASS; G17a M1a has signed evidence and is passed in the catalog; G17b M1b is implemented and locally validated, annotated gate tag `gate-v0.0.54-g17b-r2` is created, and signed CI evidence passes and the catalog records G17b as passed; G17c M2 product and local validation are complete, but the gate remains open |
| Current stage | v0.0.52 is released with G16a/G16b PASS; G16c on `tc-0.0.53` is PASS with rollback tag `gate-v0.0.53-g16c-corrective-4`; M1a/G17a and M1b/G17b on `tc-0.0.54` have signed evidence and catalog acceptance; M2/G17c implements the condition environment, Token selection, conditional imports, entry points and four diagnostics, with local validation complete and no gate tag created; M3–M5/G17d dynamic memory is frozen but unimplemented; giant-source modularization and the source-size gate are complete |

The 0.0.47 delivery keeps language semantics, all 51 opcodes, the 80-code diagnostic set and the ABI
unchanged while adding the project model and development/debugging toolchain. Version 0.0.48 delivers
four-profile 4 KiB alignment, runtime modularization, section GC, `D+1` frames, dual arenas and S11
artifact/determinism gates. Version 0.0.49 delivers field/small-struct copy, frame/call and floating-point
fast paths, with ARM32 F64 remaining software-implemented. Both releases closed G12 and G13 respectively.
Later version order is defined in the
[TC Development Goal Plan 0.0.51–0.0.61](docs/plans/TC开发目标规划-0.0.51-0.0.61.md).

The 0.0.50 [language standard](docs/standards/TC语言及编译器标准-0.0.50.md),
[inline assembly/runtime intrinsics design](docs/designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md)
and [development test plan](docs/plans/TC开发计划-0.0.50.md) are frozen. They define AOT-only raw asm,
52 source opcodes, 53 internal IR opcodes, 87 diagnostic codes and the private intrinsics boundary;
G14-A–G14-H pass and v0.0.50 is released. Current engineering conventions also include toolchain/calibration
binding for performance baselines, review-evidence JSON/JUnit/worktree/output-identity integrity
validation, build-tree product-tool discovery, root-aware permission tests and deterministic LEX-fuzz
sharding with unchanged total coverage. Release gates also cover raw-asm literal-pool/mapping-symbol
source audits, ELF REL addends, raw-line/label scale regressions, CI required-tool and tracked-fixture
checks, and upward-only performance environment-B0 iteration calibration.

The 0.0.50 standard is the sole normative authority. The intrinsics registry uses only TC core
types, and helper calling conventions are not ABI contracts. Raw-asm directive rejection covers
labels, statement separators and block comments; object-symbol audits distinguish raw-asm and
compiler origins.

Current entry points are `frontend.inline_asm`, `ir.asm_intrinsics`,
`backend.inline_asm_shape`, `backend.asm_execution`, `runtime.intrinsics`,
`conformance.s12_inline_asm`, `determinism.s12` and `adversarial.inline_asm`.

## Quick start

### Build and test

```sh
cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang
cmake --build .tmp/build
# Raw full CTest for diagnosis; evidence-producing validation uses acceptance + closeout below
ctest --test-dir .tmp/build --output-on-failure -j 4

# macOS daily fast verification (Release statistics, up to four CTest jobs)
python3 tests/run.py --preset macos-dev --parallel
# Optional Ninja + automatically discovered ccache/sccache
python3 tests/run.py --preset macos-dev-cache --parallel
# macOS full verification (separate build, two internal and two CTest jobs)
python3 tests/run.py --preset macos-dev-full --parallel

# Run a direct script with the CMake-configured toolchain environment
python3 tests/run.py --build-dir .tmp/build --exec -- \
  python3 tests/tools/s9_capacity_report.py --check

# PR impact analysis (shared contracts, CMake, test infrastructure or workflows select the full suite)
python3 tests/tools/test_impact.py --base <base-sha> --head HEAD --build-dir .tmp/build
# Local staged, unstaged and untracked changes
python3 tests/tools/test_impact.py --worktree --build-dir .tmp/build
# Full verification: create core evidence, then run/reuse gates and 51 closeout checks
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --shard-count 4 --all-shards --mode single \
  --test-jobs 4 --resume
# Complete closeout gates (2 automation gates + 51 closing checks; 48 reuse CTest evidence)
python3 tests/closeout.py --build-dir .tmp/build
# Run only the 51 closing checks after gates have completed
python3 tests/closeout.py --build-dir .tmp/build --phase static
# Resume after interruption; --no-resume-static forces every closing check to rerun
python3 tests/closeout.py --build-dir .tmp/build --phase static --no-resume-static
# Run only the automation gates; --no-reuse-gates forces the raw gates
python3 tests/closeout.py --build-dir .tmp/build --gates-only --no-reuse-gates
```

Build requirements: Clang with strict C11 and GNU language extensions disabled, CMake 3.16+, Python 3
and a POSIX 2008 environment. Host feature-test macros, portable arithmetic and file/process
interface conventions are listed in
[`src/CONTRACTS.md`](src/CONTRACTS.md#implementation-language-and-host-boundary).

Optional build acceleration uses Ninja and ccache/sccache. These tools affect development builds
only and do not change test semantics:

```sh
# macOS (Homebrew)
brew install ninja ccache
# or: brew install ninja sccache

# Debian/Ubuntu
sudo apt-get install ninja-build ccache
```

`macos-dev-cache` uses Ninja and sets `TC_COMPILER_CACHE=AUTO`, preferring ccache and then sccache.
Formal evidence builds default to `TC_COMPILER_CACHE=OFF`. The cache accelerates C compilation only;
it does not cache QEMU or CTest execution.
Compiler launchers stay in `CMakeCache.txt` and out of the semantic `tc-toolchain.json` manifest.
Reproducible checks inherit the candidate generator and launcher. Use `ccache --show-stats` or
`sccache --show-stats` for observational cache-hit statistics.

Common verification entry points:

```sh
# Fast unit, toolchain and consistency regressions
ctest --test-dir .tmp/build -L '^fast$' -j 4 --output-on-failure

# Source-size budget (new C/H files fail above 2,500 lines or 120 KiB)
ctest --test-dir .tmp/build -R '^toolchain\.source_size$' --output-on-failure

# Adversarial tests (default labels: fast=21, slow=14; statistics builds use slow=15)
ctest --test-dir .tmp/build -R '^adversarial\.' -j 4 --output-on-failure

# Focused 0.0.49 backend-efficiency gates
ctest --test-dir .tmp/build --output-on-failure \
  -R '^(backend\.(opt_facts|frame_analysis|report|execution|asm_shape|frame_abi|float_fuzz|report_cli|perf)|toolchain\.backend_efficiency_(manifest|report|fp|fp_state|perf))$'

# Bounded parallelism and observational metrics (gate semantics are unchanged)
ctest --test-dir .tmp/build -R '^harness\.conformance$' --output-on-failure
TC_TEST_METRICS=1 ctest --test-dir .tmp/build \
  -R '^toolchain\.runtime_layout$' --output-on-failure

# S1 determinism phase/shard feedback (not a replacement for determinism.s1)
python3 tests/determinism/s1_determinism.py .tmp/build/src/driver/tc-vm \
  .tmp/build/tc_adapter.py tests/conformance .tmp/determinism-shard \
  --phase repeated --shard-index 0 --shard-count 8

# Compile, artifact-size and VM/QEMU baseline; timing/RSS are not gate thresholds
python3 tests/tools/performance_baseline.py \
  --tc-vm .tmp/build/src/driver/tc-vm --tc-aot .tmp/build/src/driver/tc-aot \
  --output .tmp/performance-baseline.json --profile aarch64-baremetal \
  --iterations 100 1000 10000 --repeat 3 --qemu qemu-system-aarch64
```

### Test dependencies

S7/S8/S9/S10 differential and toolchain tests require `clang`, `llvm-ar` (or the matching target ar),
`llvm-nm`, `ld.lld`, `qemu-system-aarch64`, `qemu-system-arm` and `qemu-system-riscv32` by default.
DWARF verification also needs `llvm-dwarfdump`, and real-gdb smoke tests need `gdb` (or
`gdb-multiarch`). Configuration fails when a required tool is missing.

`-DTC_ENABLE_AOT_TESTS=OFF` only disables lld/qemu-dependent CTest entries; building the target
runtimes still requires clang and llvm-ar (or the matching target ar).

CMake writes `.tmp/build/tc-toolchain.json` with the selected clang, LLVM, lld, QEMU and debugger
paths. CTest and direct scripts consume the same manifest through `tests/toolchain.py`; no manual
PATH prefix is needed. Release `tc-aot` still discovers tools from PATH so bundles stay relocatable.

## Tool entry points

| Entry point | Purpose |
| ----------- | ------- |
| `tc` | Project initialization and in-project tests |
| `tc-vm` | Static checks followed by reference VM execution |
| `tc-aot` | Static checks followed by assembly or target artifact generation |

```sh
# Initialize a project
tc --init-project demo

# Run project tests
tc --test

# Execute the reference VM
tc-vm --profile=aarch64-baremetal program.tc

# Generate an AArch64 bare-metal ELF
tc-aot --profile=aarch64-baremetal --emit=elf --output=program.elf program.tc
```

### Common check and observation switches

- `--syntax-only`: LEX/SYN only.
- `--sem-only`: LEX/SYN/IMPORT/SEM.
- `--static-only`: all static stages, including CT and IR finalization.
- `--dump-ir[=<path>]`: dump finalized IR.
- `--dump-linemap[=<path>]`: dump the shared JSON v3 line map.
- `--stats`: emit compilation or runtime statistics; `--stats-out=<path>` selects the destination.
- `--diag-format=text|json`: select the diagnostic format.

Exit 0 from a partial check does not claim a valid program. A normal `tc-vm` invocation executes the
program, and a normal `tc-aot` invocation generates a target artifact.

### Project tool `tc`

- `tc --init-project [--] <name>` creates the full template in the canonical current directory,
  creates only missing targets, and supports identity preflight and failure rollback.
- `tc --test [--test-timeout=<seconds>] [--] [test_name...]` runs `tests/*/main.tc` inside the
  project root in name-byte order and reports pass/fail; an empty `tests/` directory reports
  `0 tests`; an omitted or zero timeout has no deadline.

### Reference VM `tc-vm`

A normal invocation executes the reference VM after static checks: normal termination exits 0, and
the first `TC_RE_*` trap exits 1.

- `--profile=w32` selects the 32-bit static profile; other profiles are listed below.
- `--checked` adds UB access checks without changing mandatory traps.
- `--opt=O0|O2` is currently a zero-pass baseline with identical semantics.
- `--trace=ir,call,mem,io,trap` supports text/jsonl, limits and a separate output destination.
- `--gdb` (with `--gdb=0` still accepted) starts a local GDBstub: Linux and macOS use a
  Unix socket in a private `0700` directory, with `SO_PEERCRED` on Linux and `getpeereid`
  on macOS for same-UID/GID authentication. Nonzero ports are usage errors. It requires
  `--gdb-stdout-journal=<dir>`,
  is read-only by default, and `--gdb-allow-write` enables restricted writes.

### Native backend `tc-aot`

A normal invocation emits target assembly after static checks. `--emit=asm|obj|elf|flat` generates
assembly, an ELF relocatable object, an ELF executable or a flat binary; `--output=<path>` selects
the artifact path.

- `--checked` generates a checked build.
- `--opt=O0|O2` is currently a zero-pass baseline.
- `--profile=` selects the target profile.
- `--device=reject|read|readwrite|volatile` overrides the platform instance device policy.
- `--debug` emits `.loc`, source comments and minimal DWARF v4 debug information; flat images have
  no final debug sections.
- A profile without a backend/toolchain mapping exits 70 without publishing a wrong artifact.

## Current capabilities

### Compiler and reference VM

- Complete LEX/SYN, module discovery/IMPORT, names/types/conversions/layout and static instruction
  shape checks.
- CFG, reachability, definite initialization, returns, call ordering, safety contexts and the
  annotation matrix.
- Demand-driven CT evaluation, caching, strict error mapping and static initializers.
- Flat IR finalization, freezing, deterministic printing and geometric growth.
- W-aware runtime semantics for integers, floats, conversions, exact formatting and input.
- Reference VM with five regions, objects/field sub-objects, pointer states, all 51 base source
  opcodes and private intrinsics (raw asm is AOT-only),
  calls/`D`, I/O, mandatory traps, commit semantics and checked-build checks.
- Layout, frame, temporary and argument-copy arithmetic is non-wrapping, and VM field
  accesses enforce object ranges. Import closure, diagnostic count, duplicate-name checks
  and binary test sidecars have explicit resource budgets.
- Isolated 32/64 profiles; the VM executes `aarch64-linux-user`, `aarch64-baremetal`,
  `arm32-baremetal`, `riscv32-baremetal` and `w32`.

### AOT targets

| Profile | Architecture and ABI | Platform instance |
| ------- | -------------------- | ----------------- |
| `aarch64-linux-user` | AArch64 / AAPCS64 | qemu-system-aarch64 + semihosting |
| `aarch64-baremetal` | AArch64 / AAPCS64 | PL011 UART0 stdout/stdin, UART1 exit record, PSCI |
| `arm32-baremetal` | Cortex-M7 / AAPCS32 ILP32 softfp | MPS2 AN500, semihosting stdout, CMSDK UART0 exit record |
| `riscv32-baremetal` | RV32IMAFDC / ILP32 soft-float ABI | QEMU virt, NS16550A UART0, semihosting exit record, SiFive finisher |

All three native backends cover all 51 base source opcodes and AOT-only raw asm, with
private-intrinsic lowering. They support checked builds, multi-size and unaligned
accesses, static data, reset entry, BSS clearing, ELF/flat artifacts and far branches. ABI rules and
scope limits are in the [ABI rule matrix](tests/conformance/abi/README.md).
All three backends share a dynamic ordered source-file table and deterministic hash index, with no
fixed 256-file limit; 255/256/257 boundaries and trap/location metadata are covered across four profiles.

The 0.0.49 backend-efficiency fast paths are integrated: four-profile direct field access and
1–16 byte small-struct `copy`, conservative frame analysis with inline frame tables, native
AArch64 F32/F64, ARM32 F32 and RISC-V32 F/D arithmetic/comparison. ARM32 F64 remains a software
helper; `mod`, float↔integer casts and unproven cases continue to use helpers.
`tc-aot --opt-report[=<path>]` emits stable JSON while reusing output-identity checks and atomic
publication.

### Debugging, observation and project capabilities

- IR dumps, VM traces, statistics, structured trap context and diagnostic JSONL.
- Shared deterministic line maps, AOT `.loc`/source comments/DWARF v4, VM synthetic addresses and
  debug ELF output.
- Source-level debugging evidence entry points: `t2.debug` and `t2.gdb`; VM protocol regression
  entry point: `vm.gdb.protocol`.
- VM GDBstub with breakpoints, step/continue, monitor, extended restart, atomic stdout journal and
  resumable stdin.
- `tc.project` v1, canonical roots, ordered include roots, project-root-relative display paths and
  fd-anchored module identity.
- Atomic initialization, rollback, private snapshots, timeouts and bounded stream capture for
  `tc --init-project` and `tc --test`.
- CMake presets, unified `tests/run.py` (including `--exec`), `tests/acceptance.py` single-process/
  sharded scheduling with a versioned duration model, `tests/closeout.py` 51-obligation reuse,
  `tests/tools/acceptance_bundle.py` candidate evidence packaging/verification,
  `tests/tools/test_impact.py` PR impact analysis, `tests/tools/acceptance_report.py` telemetry,
  build-tree toolchain manifests, `tc-reduce`, deterministic shards and performance/scale baselines.
  CI/ASan/Release share candidate evidence, while nightly runs performance and long-scale suites independently.
   macOS daily verification uses the `macos-dev`/`macos-dev-cache`/`macos-dev-full` presets and
   `tests/run.py --parallel`.
   CI uses fixed correctness/evidence lanes, verified build-artifact reuse, one macOS
   build/host/G16-preparation job and soft wall-clock budgets; aggregate jobs emit `timing.json`.
- Test infrastructure supports bounded `--jobs` parallelism, Linux procfs/cached macOS libproc
  process snapshots, targeted incremental mutation builds, and observational `TC_TEST_METRICS=1`
  timing/subprocess counters. Harness case/cleanup deadlines are independent, process/watcher
  joins are bounded, and concurrent stress plus process-identity adversarial entries are available.
- Test scheduling now shards the 96 `adversarial.mutation` mutants across four isolated builds,
  measures `backend.perf` through one shared environment baseline plus four profile entries, and
  splits `frontend.memory_baseline` into twelve report entries. `RUN_SERIAL` dropped from 40 to 7;
  heavy jobs use CPU resource groups and the shared `tc-heavy` lock.
- `tests/tools/acceptance_report.py --top N` reports slow items. `duration_s` is testcase time,
  `effective_duration_s` includes attributed fixtures, and `shard_duration_s` is batch wall time.
  There is no end-to-end timer covering build, core, gates, closeout and the static checklist;
  timing and cache-hit statistics remain observational.
- Independent arithmetic/diagnostic/pointer oracles, filesystem identity attacks, release-workflow
  negative mutations, tool/module/runtime-buffer failure closure, harness deadline/cleanup/
   process-identity checks, 44 layout mutants and 96 critical source/evidence mutants.
- The real runtime allocator aligns headers and payloads to 16 bytes; `runtime.allocator` covers
  alignment, splitting, reuse, realloc and capacity boundaries, while
  `conformance.s11_runtime_alloc` covers four-profile 16 KiB float tokens and mixed reads.
- `tests/closeout.py --base <revision>` adds a committed branch-diff whitespace gate; adversarial
  review evidence uses the [shared schema](docs/gates/schemas/adversarial-review-evidence.schema.json)
  and can be collected from CTest JUnit, the build-tree toolchain manifest and artifact hashes.
  Validation enforces RFC3339 timestamps, exact commit/SHA lengths, unique JSON keys, finite numbers,
  result-count invariants, JUnit summary/testcase/result-node consistency, a clean worktree and output
  identity, rejecting SKIP, disabled, empty, nested, count-only and hidden-failure reports.
- Product tools resolve from `TC_BUILD_DIR` with strict manifest, build/manifest root-consistency
  and explicit-override checks, permission-negative tests drop to `nobody`, and LEX fuzz uses
  8×25 deterministic shards with global trial reporting.
- Automatic and manual tag releases share commit/tag and signed-evidence gates, SHA-pinned actions,
  read-only default permissions, and bans on `pull_request_target` and fail-open steps. The 0.0.51
  release orchestration also requires candidate bundles to depend on the macOS host job, a bounded
  wait for successful tag CI and ASan runs, and rejection of already-published releases.
  Starting with 0.0.54, signed Release Evidence triggers Release, creates the tag and publishes without rerunning the full CI/ASan matrix for the tag.

### Verification status

- The default build registers 204 CTests, including 108 fast tests; the statistics build registers 233 CTests. Closeout runs 2 automation gates and 51 closing checks. Forty-eight checks reuse identity-matching CTest evidence and three independent audits run in parallel.
- The test-flow acceleration passes core acceptance 177/177, gates 33/33, closeout 51/51 and the independent static checklist 51/51. Core plus gates cover all 209 effective CTest items with no missing, duplicate or extra entries.
- The Ninja + ccache build passes the same core/gates/closeout/static-checklist validation. Cache-hit rates and phase timings remain observational and do not change evidence identity or gate conclusions.
- Source modularization is complete: SEM, IRGen, the project test runner, AOT driver, three backend emitters and the GDBstub are split by responsibility. `toolchain.source_size` currently scans 233 C/H files with zero hard violations, an empty allowlist and 13 soft warnings.
- PRs run fast and impacted tests, with single-batch CTest for full fallback. Pushes/`workflow_dispatch` run the complete Linux core/gates/closeout matrix on a Release statistics build; pushes also run the privileged GDB peer gate, while macOS runs parallel fast tests, representative AOT smoke tests and isolated `conformance.s10_long_branch` evidence. Linux core excludes the macOS-B0-toolchain-bound `frontend.memory_time`; macOS records it as isolated acceptance evidence, and Linux validates that report against the macOS build artifact before merging it into the G16a/G16b bundles. ASan core excludes `frontend.memory_reproducible` and `frontend.performance_time`, which require non-sanitizer companion/candidate builds. Long-branch log/JUnit evidence is included in the signed G16a/G16b bundles and rerun independently by Release; release tags do not rerun the full matrix.
- The 0.0.46 baseline remains harness 880/880 (608 compile, 131 tool, 133 run, 8 property); the current coverage matrix is 681/683.
- The independent `GDB Evidence` workflow produces real-gdb signed evidence for all four profiles and passes the release audit.
- **G0–G16c PASS; v0.0.52 is released.** The current development branch uses language/contract 0.0.54/3.
- G16c is closed: frontend indexes, dynamic AOT source-file tables, telemetry, Bfc scale/fit reports, all 16 formal mutations and the evidence bundle are delivered. The active evidence commit is `9849e3f56884e9772332f6a8f2d0571094b5acd4`, and the rollback tag is `gate-v0.0.53-g16c-corrective-4`.
- The 0.0.54/G17 M0 v2 contract is frozen, and M0 v3 adds conditional compilation and is frozen again. M1a implements source roots/packages, dotted imports, shared/longest prefixes, legacy single-import compatibility, the private `std.*` root and VM/AOT/`tc --test`/diagnostic integration. The four G17a CTests, independent Oracle and seven formal mutations pass. Expanded adversarial coverage checks hardlink/symlink identity, shared static storage, root budgets, first-match resolution, lazy v1 implicit-source binding and per-test preflight isolation. Annotated gate tag `gate-v0.0.54-g17a-r2` is created; full local CTest/closeout pass and signed CI evidence passes, and the catalog records G17a as passed. Enum `switch` uses underlying integer values; bare pointers do not promise provenance after address reuse; G17d defines explicit heap/metadata budgets, per-profile type descriptors and internal slot generations. Gate/Phase/Release Evidence are separated, the release catalog records immutable gate evidence references and supports conditional `not_applicable` gates, and the host matrix is derived from measurement host reports.
- M1b/G17b implements enum SYN/SEM/CT/IR lowering, four enum diagnostics and W32/W64 plus four-profile AOT parity. Six focused CTests, independent Oracles, `G17-MUT-14`–`G17-MUT-18`, full local CTest, closeout and the full adversarial suite pass. Expanded adversarial coverage includes all underlying types, literal/const_expr boundaries, forced hash collisions, the signed `-1` auto-increment boundary, cross-module CT start order, exact diagnostics, comparison/switch/sizeof edges and four-profile AOT ABI boundaries. Annotated gate tag `gate-v0.0.54-g17b-r2` is created; signed CI evidence passes and the catalog records G17b as passed.
- M2/G17c implements a closed Boolean condition environment, `cond_expr`, directive/Token selection, conditional imports, caller condition inputs, source-span preservation and four conditional diagnostics without changing opcodes, IR or ABI. The independent Oracle and `G17-MUT-19`–`G17-MUT-24` pass. Expanded adversarial coverage checks exact raw-asm termination, inactive charset/diagnostic ordering, expression/group depth, 256/257 condition sets, host/cwd/optimization isolation, SEM/CT suppression, module propagation and nested AOT pre-scan; it found and fixed raw-end and inactive-branch first-diagnostic defects. No Gate Evidence or annotated tag is generated. M3–M5/G17d dynamic memory remains frozen but unimplemented.
- 0.0.52 G16a/G16b pass and are included in the v0.0.52 release. Active rollback tags are recorded in the PhaseSpec.
- Current gate contracts require rollback tags to point exactly at the evidence commit, separated Gate/Phase/Release Evidence, immutable catalog gate evidence references and a host matrix derived from measurement host reports. The R2 final candidate receives signed Release Evidence binding all passed train gates, N/A records for `not_applicable` gates, CI/ASan/G11, host matrix and artifact hashes. Release tags must be registered in the release catalog; default CI permissions remain read-only and AOT workspace replacement fails closed. `release.layout` covers symlinked-TMPDIR path redaction.
- The default development flow assesses adversarial coverage: PRs run fast/impacted adversarial tests, while candidates and branch closeout run the full adversarial suite and a `review-tc-code` self-review. Review primarily targets `src/**/*.c` and `src/**/*.h`; Python files are supporting test, evidence and toolchain code.
- CI/ASan produce signed candidate/ASan acceptance bundles for pushes. The macOS `test-host` job builds, runs host smoke, records isolated `frontend.memory_time` acceptance and long-branch evidence, prepares G16 reports, stress/reproducible and ASan evidence, and emits a measurement host report on one runner, avoiding repeated hosted macOS arm64 runner acquisition. The Linux `g16-evidence` job validates the macOS acceptance commit/worktree/toolchain/cache/build-artifact identity before bundling, attesting and uploading. Typed stress, reproducible-build and ASan/UBSan evidence is included, and `time_sampling` binds the frozen iteration count, warmup count and candidate/baseline observational report hashes. Release uses the candidate branch ref and run IDs recorded in Release Evidence to verify candidate/ASan/G11, validates every passed train gate evidence and `not_applicable` gate N/A record through immutable catalog references, then reruns long-branch, branch-diff and release-audit checks. The PR template records impact analysis and adversarial coverage instead of repeating the full suite.
- Current evidence entry points and reproduction commands are in [gate status](docs/gates/README.en.md),
  the [0.0.53 G16c record](docs/gates/TC-G16c门禁报告-0.0.53.md),
  the [0.0.54 G17 record](docs/gates/TC-G17门禁报告-0.0.54.md),
  the [0.0.52 G16 record](docs/gates/TC-G16门禁报告-0.0.52.md),
  the [G12 record](docs/gates/TC-G12门禁报告-0.0.48.md),
  the [G13 record](docs/gates/TC-G13门禁报告-0.0.49.md),
  the [G14 record](docs/gates/TC-G14门禁报告-0.0.50.md),
  the [G15 record](docs/gates/TC-G15门禁报告-0.0.51.md) and [tests/README.md](tests/README.md).

## Development roadmap

| Version | Theme | Gate |
| ------- | ----- | ---- |
| 0.0.48 | Bare-metal size reduction and runtime modularization | G12 |
| 0.0.49 | Backend efficiency: structs, stack frames/calls, AArch64/ARM32 F32 and RISC-V32 F/D fast paths | G13 |
| 0.0.50 | Inline assembly and hidden runtime intrinsics | G14 |
| 0.0.51 | Release orchestration, gate tags and release-safety hardening | G15 |
| 0.0.52 | Compiler front-end memory and compile-time performance | G16a/G16b |
| 0.0.53 | Front-end algorithmic complexity, compile-performance architecture and AOT source-file locations | G16c |
| 0.0.54 | Dotted module paths, enums, conditional compilation, SLI, per-profile type descriptors, metadata, internal slot generations and typed allocator | G17a/G17b/G17c/G17d |
| 0.0.55 | Frame-local scratch and fixed-depth Region Allocator | G18 |
| 0.0.56 | G19a caller-buffer I/O and G19b Region formatting | G19a/G19b |
| 0.0.57 | ISR event queue, safe-point dispatch and deterministic interrupts | G20 |
| 0.0.58 | TaskDesc, schedule table, RAM manifest and static tasks | G21 |
| 0.0.59 | Continuous target manifest and private link-boundary freeze | G22 |
| 0.0.60 | G23a execution facts and G23b VM run-state pooling | G23a/G23b |
| 0.0.61 | Deterministic TAC optimizer | G24 |

Each required gate produces an immutable rollback tag: historical R0/G15 single gates use `gate-vX.Y.Z`; from 0.0.54 onward all gates use `gate-vX.Y.Z-g<gate>`. A conditional subgate that is not started is recorded as `not_applicable` in the catalog with an explicit N/A decision. Formal Releases are batched into the R0–R4 release trains; the release catalog registers train membership, and the release gate verifies that every passed gate tag is an ancestor of the final candidate commit, every N/A record is bound, and the final candidate has signed Release Evidence. G16c is a mandatory prerequisite for G17 standard-library implementation; R1/`v0.0.52` is unchanged and G16c belongs to R2. G19a does not depend on G18, G24 depends only on G23a, and G23b does not enter the product path unless its prototype proves a benefit. Later designs must satisfy the A1–A10 admission constraints. Fixed-buffer and string standard libraries, core arrays, core strings/literals, source-level C FFI, general concurrency and SSA/regalloc/inlining stay outside the mainline.

Dependencies, milestones, risks and exit conditions are defined in the
[TC Development Goal Plan 0.0.51–0.0.61](docs/plans/TC开发目标规划-0.0.51-0.0.61.md).

## Contracts and limits

- **Both 32-bit and 64-bit are targets**; `usize`/`isize` are platform-word types and
  `ptr<T>`/`fnptr` are `usize` wide.
- **Closed diagnostic set**: the 0.0.54 table contains 95 codes (80 `TC_CE_*` + 15 `TC_RE_*`); the seven asm-specific, four enum and four conditional-compilation diagnostics are emitted by product code.
- The current baseline remains zero-pass; optional SSA/regalloc/inlining passes are not implemented.
- No C host public library, embedding API or ABI is provided; private entry points are
  `tc`/`tc-vm`/`tc-aot`.
- Implementation errors share one mapping: `OK`→0, `USAGE`→2, `IO/UNAVAILABLE/OOM`→70,
  `INTERNAL`→71.
- Documented limits: 4 MiB source, 16 KiB token, 64 MiB CT constant image, 256 type/block nesting
  levels, 8192 modules, 256 import depth and 4096 diagnostics. Exceeding them is an
  implementation error (exit 71), not a language diagnostic.
- `tc --test` caps each `stdout.bin`/`stdin.bin` at 64 MiB; exceeding the cap is a usage error (exit 2).
- AOT additionally enforces `frame_total*(D+1) <= stack_size`; the ARM32 code window is 1 MiB.
- Target selection, ABI, region bases, runtime seams and test conventions are in
  [src/CONTRACTS.md](src/CONTRACTS.md) and [tests/README.md](tests/README.md).

### AOT resource layout

By default, `tc-aot` resolves runtime archives from `resources/runtimes/` and linker scripts from
`resources/linker-scripts/` beside the actual executable. Each release package contains the three
entry points and the complete `resources/` tree and remains usable after the whole package is moved.
The release package does not bundle the compiler toolchain; `tc-aot` resolves `clang` and `ld.lld`
from `PATH`.

## Documents

| Document | Purpose |
| -------- | ------- |
| [TC Language and Compiler Specification 0.0.46](docs/standards/TC语言及编译器标准-0.0.46.md) | Clean-sheet baseline for language semantics, diagnostics, compiler requirements and platform profiles |
| [TC Language and Compiler Specification 0.0.50](docs/standards/TC语言及编译器标准-0.0.50.md) | Normative authority for the 0.0.50 language increment and G14 implementation |
| [TC Native Compiler Design 0.0.46](docs/designs/TC原生编译器设计说明书-0.0.46.md) | Flat TAC IR, runtime, platform profiles, backend and phasing |
| [TC Development Test Plan 0.0.46](docs/plans/TC开发测试计划-0.0.46.md) | Stages, gates, coverage and traceability |
| [TC Development and Debugging Toolchain 0.0.47](docs/designs/TC开发调试工具链-0.0.47.md) | Toolchain scope, interface contracts and current capabilities |
| [TC Project Model 0.0.47](docs/designs/TC工程模型-0.0.47.md) | Project layout, `tc.project`, init/test, root anchor and path rules |
| [TC Development Goal Plan 0.0.51–0.0.61](docs/plans/TC开发目标规划-0.0.51-0.0.61.md) | Version goals, milestones, dependencies, risks and acceptance gates |
| [TC Development Test Plan 0.0.48](docs/plans/TC开发计划-0.0.48.md) | 0.0.48 development/test plan and G12 gate |
| [TC Runtime Modularization Design 0.0.48](docs/designs/TC运行时模块化设计-0.0.48.md) | 0.0.48 modules, private APIs, build/link and arena design |
| [TC Backend Efficiency Design 0.0.49](docs/designs/TC后端执行效率设计-0.0.49.md) | Field/copy, frame/call, floating-point, report and backend-capability contracts |
| [TC Development Test Plan 0.0.49](docs/plans/TC开发计划-0.0.49.md) | M0a–M4, performance criteria, test system and G13 gate |
| [TC Inline Assembly and Runtime Intrinsics Design 0.0.50](docs/designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md) | Raw asm, IR, backends, line maps and private intrinsics |
| [TC Development Test Plan 0.0.50](docs/plans/TC开发计划-0.0.50.md) | M0a–M4, four-profile capability matrix, test system and G14 gate |
| [TC Front-end Memory Optimization Design 0.0.52](docs/designs/TC前端内存优化设计-0.0.52.md) | Front-end lifetimes, containers, parse layout, DI, retained index, IR ownership and telemetry |
| [TC Development Test Plan 0.0.52](docs/plans/TC开发计划-0.0.52.md) | M0–M5, memory baselines, focused tests, adversarial coverage and G16a/G16b gates |
| [TC Compile-performance Architecture and Algorithmic Complexity Design 0.0.53](docs/designs/TC编译性能架构与算法复杂度设计-0.0.53.md) | Front-end hot paths, field/CT/label indexes, deterministic direct mappings, telemetry and AOT source-file locations |
| [TC Development Test Plan 0.0.53](docs/plans/TC开发计划-0.0.53.md) | G16c fixtures, metrics, sampling, CTests, 16 mutations, stage exits and rollback |
| [TC PhaseSpec 0.0.53](docs/plans/TC-PhaseSpec-0.0.53.json) | Machine-readable G16c scope, metrics, fixtures, AC/Oracle/mutation mappings, conditional items and rollback |
| [TC G16c Acceptance Plan 0.0.53](docs/plans/TC-G16c验收方案-0.0.53.md) | G16c evidence levels, independent Oracles, hard gates, evidence validator and sign-off checklist |
| [TC Release Catalog and Evidence Model 0.0.54](docs/designs/TC发布目录与证据模型-0.0.54.md) | Release catalog, immutable gate evidence, Gate/Phase/Release Evidence and host identity |
| [TC Language and Compiler Specification 0.0.54](docs/standards/TC语言及编译器标准-0.0.54.md) | 0.0.54 frozen: source roots/packages, dotted module paths, enums, conditional compilation, 95 diagnostics and contract 3 |
| [TC Module Paths and Enums Detailed Design 0.0.54](docs/designs/TC模块路径与枚举设计-0.0.54.md) | G17a source roots/package identity and G17b enum lowering |
| [TC Conditional Compilation Detailed Design 0.0.54](docs/designs/TC条件编译详细设计-0.0.54.md) | G17c condition environment, Token selection, conditional imports, diagnostics and determinism |
| [TC Dynamic Memory and Host Objects Detailed Design 0.0.54](docs/designs/TC动态内存与宿主对象详细设计-0.0.54.md) | G17d typed allocation, slot generations, metadata budgets and `std.mem` |
| [TC Development Test Plan 0.0.54](docs/plans/TC开发计划-0.0.54.md) | G17a/G17b/G17c/G17d scope, milestones, Oracles and acceptance |
| [TC PhaseSpec 0.0.54](docs/plans/TC-PhaseSpec-0.0.54.json) | Machine-readable G17 scope, API, budgets, dependencies and rollback |
| [0.0.54 G17 record](docs/gates/TC-G17门禁报告-0.0.54.md) | G17a/G17b M1a/M1b implementation, expanded adversarial coverage, evidence entry points and current limits |
| [0.0.53 G16c record](docs/gates/TC-G16c门禁报告-0.0.53.md) | G16c PASS conclusion, evidence commit, rollback tag, evidence entry points and limits |
| [0.0.52 G16 record](docs/gates/TC-G16门禁报告-0.0.52.md) | G16a/G16b core frontend-memory and scale-expansion gates, Bfa/Bfb, M4 N/A, evidence bundles and release status |
| [G12 gate record](docs/gates/TC-G12门禁报告-0.0.48.md) | 0.0.48 gate conclusion and current limits |
| [G13 gate record](docs/gates/TC-G13门禁报告-0.0.49.md) | 0.0.49 gate conclusion and current limits |
| [G14 gate record](docs/gates/TC-G14门禁报告-0.0.50.md) | 0.0.50 gate conclusion and current limits |
| [G15 gate record](docs/gates/TC-G15门禁报告-0.0.51.md) | 0.0.51 release orchestration and local gate conclusion |
| [Gate status](docs/gates/README.en.md) | G0–G16c PASS and current G17a implementation/evidence status |
| [Adversarial testing and review plan](docs/process/对抗性测试与审查方案.md) | Independent oracles, mutation, filesystem identity, release gates and review checklist |
| [Testing guide](tests/README.md) | CTest entry points, labels, evidence, determinism and performance baselines |
| [Documentation map](docs/README.en.md) | Entry point and reading order |

## Repository layout

```text
docs/                 standards/, designs/, plans/, process/, gates/
src/
  base/               assertions, version, canonical/display path context
  contract/           contract checks and zero-pass policy
  diagnostic/         closed 95-code set, generated table and first diagnostic
  frontend/           input num lex parse module sem* ct irgen* mem_stats vec string_pool
  ir/                 type type_width instr operand block span region object address structs
                       pointer_state asm intrinsic print linemap
  runtime/            alloc io trap profile module_loader rt_config rt_memory rt_status wide;
                       semantics semantics_float32 format input
  vm/                 interpreter, memory, observation, gdb* protocol/monitor/execution modules and debug ELF
  backend/common      target-neutral freestanding runtime, ABI/frame/opt-report/asm-audit/source-file modules and target description
  backend/aarch64     AArch64 backend and semihosting/PL011 platform instances
  backend/arm32       Cortex-M7 backend and MPS2 platform instance
  backend/riscv32     RISC-V32 backend and QEMU virt platform instance
  driver/             tc/tc-vm/tc-aot, profile selection, aot_* driver modules, temporary workspace and test_runner_*
  project/            name validation, manifest/root discovery, path binding and atomic init
tests/                unit, conformance, differential/ABI/platform, harness, golden,
                      determinism and adversarial suites
```

## Contributing

- [CONTRIBUTING.en.md](CONTRIBUTING.en.md)
- [SECURITY.en.md](SECURITY.en.md)
- [CODE_OF_CONDUCT.en.md](CODE_OF_CONDUCT.en.md)
- [CHANGELOG.en.md](CHANGELOG.en.md)

## License

See [LICENSE](LICENSE).
