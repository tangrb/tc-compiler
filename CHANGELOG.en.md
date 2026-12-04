# Changelog

## [0.0.48]

### Development planning

- Add the [0.0.48–0.0.56 development goal plan](docs/TC开发目标规划-0.0.48-0.0.56.md):
  0.0.48 starts with bare-metal size reduction and runtime modularization,
  RTOS/interrupts/concurrency are planned for 0.0.53–0.0.54, and C interoperability
  is planned for 0.0.55.
- Freeze the [0.0.48 development test plan](docs/TC开发计划-0.0.48.md) and
  [runtime modularization design](docs/TC运行时模块化设计-0.0.48.md), and register 15 fixed
  fixtures. M0 four-profile B0, fixture validation and dual-arena prototype measurements
  pass. M1 four-profile 4 KiB alignment, section GC, explicit roots and B1 also pass;
  M2 runtime module splitting, type-specific helpers, per-function sections and `runtime.unit`, and M3 `D+1` frames, dual arenas and bounded input/decimal buffers also pass. M4 four-profile integration/adversarial validation, S11 artifact/determinism gates, B1-to-final size gates and local M5 closeout are complete. The toolchain version is 0.0.48; G12 awaits signed release evidence.

### Fixes

- The arena prototype now inherits CMake compile and link flags, so ASan/UBSan builds
  no longer lack the sanitizer runtime.
- Fix null-pointer `+0` arithmetic in zero-field name paths and add W32/W64 semantic regressions.
- Align target allocator headers and payloads to 16 bytes, add direct allocator unit tests and a four-profile 16 KiB float-token/mixed-read gate.
- Add closeout `--base` branch-diff whitespace checks, make standard build commands Clang-explicit and add a shared adversarial-review evidence schema.
- Address independent review findings: harden S11 native exit and timeout process-tree cleanup, expand allocator realloc/ILP32 layout tests, fix CTest property and documentation fallback counts, and bind Release branch-diff checks to the latest stable release tag.

### Test infrastructure

- Add 0.0.48 M0 fixed-fixture baselines, independent ELF/section/BSS and archive-closure
  inspection, and a dual-allocator geometric-growth arena prototype; time and RSS remain
  non-threshold observations.
- Complete M1 four-profile 4 KiB alignment, section GC, explicit roots and B1; add
  all-fixture link-layout checks and `adversarial.runtime_layout` with 49 fail-closed
  checks and 20 negative mutants. M2 expands this to 75 checks and 35 M1/M2 mutants.
- Make adversarial-coverage assessment, the full adversarial suite and `review-tc-code`
  self-review part of the default development flow. `tests/closeout.py` now runs the
  diff and adversarial gates automatically; CI/ASan/Release expose explicit gate steps,
  and the PR template requires review and adversarial results.
- Optimize test infrastructure with Linux procfs/macOS libproc process snapshots,
  incremental mutation builds, bounded parallelism for size/layout, S9/S10, ABI fuzz
  and determinism, plus optional `TC_TEST_METRICS=1` timing/subprocess observations.
- Expand adversarial coverage with M0 tool failure closure, input-token, pointer-state,
  filesystem-identity and release-workflow cases, and increase source mutants to nine.
  Fix ELF32 program-header parsing and arena injector-anchor failure closure.
- Unify the test toolchain environment with a configure-time build-tree manifest shared
  by CTest and direct scripts, plus `tests/run.py --exec` and `tests/closeout.py`; this
  removes intermittent failures caused by manually prefixing PATH.
- Separate harness case and cleanup deadlines, bound process/watcher joins and fail
  closed on cleanup errors. Cache macOS libproc bindings, test timing logic with
  injected clocks/pollers, and use readiness/identity checks in real-process tests;
  add concurrent stress and `adversarial.harness_timeout` entries.

## [0.0.47]

### Language and contract baseline

- The toolchain version is 0.0.47; the language and contract version remains 0.0.46/1.
- The [0.0.46 language and compiler standard](docs/TC语言及编译器标准-0.0.46.md) and
  [native compiler design](docs/TC原生编译器设计说明书-0.0.46.md) remain the semantic
  and backend baseline. The implementation remains zero-pass and provides no public C
  host library or embedding API/ABI.

### Host implementation baseline

- Host code uses strict C11 and CMake disables GNU language extensions; all three
  target runtimes also compile with `-std=c11`.
- POSIX 2008 feature-test macros are translation-unit local; `realpath` uses
  X/Open 700, and Linux `_GNU_SOURCE` is limited to `getauxval(AT_EXECFN)`.
- Portable implementations replace overflow/bit-length builtins, `__int128`,
  `noreturn`/`aligned` attributes and
  `mkstemps`/`renameatx_np`/`MSG_NOSIGNAL`. The 0.0.47 baseline retained format
  attributes and target-seam inline assembly; 0.0.48 adds frozen runtime section attributes.
- IR instruction arrays use arena-backed geometric growth. The frozen `TcBlock`
  layout is unchanged, and long basic blocks no longer copy quadratically.
- AOT temporary-workspace creation, identity checks and cleanup move to the private
  `driver/aot_workspace.c` module; tool execution and artifact publication remain in
  `driver/aot_driver.c`.

### Toolchain and project capabilities

- The three private entry points are `tc`, `tc-vm` and `tc-aot`; they link only the
  private static `tc_core` library.
- The complete [project model](docs/TC工程模型-0.0.47.md) is delivered, including
  `tc --init-project`, `tc.project` v1 and `tc --test`. The compiler consumes project
  manifests, include/profile data, canonical roots and project-root-relative display
  paths.
- The [development and debugging toolchain](docs/TC开发调试工具链-0.0.47.md) implements
  IR/line-map output, observation and statistics, diagnostic JSONL, the VM GDB stub,
  the VM debug ELF, AOT source-level debugging, reproducible artifacts, a unified test
  runner and deterministic reduction.
- S1 determinism adds phase selection, deterministic shards and progress output;
  the complete gate still runs the unsharded suite.
- Added project-level StepCode skills and a closeout prompt; the documentation gate
  validates skill metadata, directory names and relative links.
- `toolchain.performance_baseline` records compilation, artifact size, VM/QEMU
  execution and RSS high-water marks; time and memory are not gate thresholds.
- The release workflow supports manual tag dispatch, validates and exports the
  commit/tag pair, and reuses those gate outputs for build and publish. Automatic
  and manual releases both require signed G11 evidence, and the release audit
  enforces this gate. The audit also requires SHA-pinned actions, read-only default
  permissions, no `pull_request_target` or fail-open steps, commit-bound evidence
  queries and identity-scoped candidate cleanup.
- Added `tests/adversarial/`: independent arithmetic/diagnostic/pointer oracles,
  filesystem identity attacks, negative release-workflow mutations and critical
  source mutation tests. S8 fuzz now runs 64 seeds per family and S10 ABI fuzz
  runs 32 seeds in CTest.
- G0–G11 PASS.

### Targets, diagnostics and exit contract

- The four AOT profiles are `aarch64-linux-user`, `aarch64-baremetal`,
  `arm32-baremetal` and `riscv32-baremetal`; the VM also has the `w32` static profile.
  All 51 opcodes are implemented.
- Diagnostics remain a closed set of 80 codes: 65 `TC_CE_*` and 15 `TC_RE_*`.
- The implementation-level exit mapping is `OK=0`, `USAGE=2`,
  `IO/UNAVAILABLE/OOM=70` and `INTERNAL=71`.
- Optional SSA/regalloc/inlining optimizations are not implemented; the compiler remains
  zero-pass.

### Verification scope

- The CI full-suite selection excludes the resource-heavy `conformance.s10_long_branch`;
  local wrap-up runs the complete registered CTest suite. The 51 static checks from 0.0.47
  remain, and current closeout additionally runs two automated adversarial/diff gates.
- `vm.gdb.protocol` currently has 451 checks.
