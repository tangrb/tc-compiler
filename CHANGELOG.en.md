# Changelog

## [0.0.49]

### Documentation

- The backend efficiency design and development test plan are frozen, covering field access, small-struct copies, frames/calls, AArch64 F32/F64, ARM32 F32 and RISC-V32 F/D fast paths.
- ARM32 F64 remains software-implemented; the language, 51 opcodes, 80 diagnostic codes, public ABI and platform mapping are unchanged.
- The documents define the M0a/M0b split, fixed performance criteria, report contract, fixture traceability and G13 gate.
- The root README, contribution guide, source/test indexes and gate navigation now include the current 0.0.49 status, FP validation coverage and mutation counts.

### M0a

- Added strict fixture manifest/traceability, the `tc-opt-report-v1` and required-native matrix draft, the RISC-V32 FP-state probe, and the four-profile dynamic-insn/ELF measurement prototype.
- FD-02 now selects the minimum iteration count satisfying both ≥1,000,000 guest instructions and startup≤1%; FD-05 uses QEMU `-accel tcg,one-insn-per-tb=on -d exec -D` ignores consecutive duplicate PCs from TCG TB-chain restarts, and stops at the target exit instruction, excluding QEMU shutdown tail while preserving independent `Trace` parsing, three repeats and fail-closed behavior.
- Fixed ARM32 function returns to balance the frame registry, with a 600-call loop/int64-return regression and a matching source mutant.

### M0b

- Added host-only `target_caps`, `opt_facts`, `frame_analysis` and `opt_report` modules with reason-code/JSON contracts; the M0b baseline leaves lowering unchanged, and M1–M4 consume them in the final implementation.
- Registered `backend.opt_facts`, `backend.frame_analysis`, `backend.report`, `backend.execution` and `backend.perf`, covering fixture static/runtime expectations and four-profile B0 cross-root determinism.

### M1–M4

- M1 adds four-profile direct field access, inline 1–16 byte small-struct `copy`, static-base/offset reuse and checked fallback; `memmove` remains a helper.
- M2 adds conservative frame analysis, inline `TcRtFrameTable` registry updates, capacity-overflow fallback, machine-leaf/saved-mask reporting, the AArch64 strict-int32 fast path and depth-`D` `call_indirect` null priority.
- M3 adds native AArch64 F32/F64, ARM32 F32 and RISC-V32 F/D arithmetic/comparison with FP-state preservation; NaN, exceptions, strict traps, `mod` and unproven cases fall back to helpers, while ARM32 F64 remains software-implemented.
- M4 adds `tc-aot --opt-report[=<path>]` with output-identity checks and atomic publication; all four-profile Bf dynamic-instruction and ELF-size gates pass.
- Review fixes cover the AArch64 inline frame-table stride and ARM32 F32 NaN-comparison helper ABI; all three backends now consume shared scalar facts, and report validation checks contract version, symbol shape and top-level source identity.
- Fixed CTest tool-discovery order and the frame-analysis unit entry point; generated-code FP-state tests now cover F32/F64 normal, NaN/Inf helper fallback, strict traps, return bits, caller state and observed helper hits on all three backends, with subprocess timeouts threaded throughout; fixed RISC-V32 `mstatus` save clobbering by the `fcsr` read and `fcsr`/`mstatus.FS` restore ordering.
- Hardened C/H failure paths: the semantic core accepts a hosted NULL trap and rejects invalid widths, frame analysis and optimization reports reject missing object/profile facts, and VM return checks, test-runner errno preservation, AArch64 semihosting clobbers, ARM32 copy-register aliasing and RISC-V32 zero-size copies have regression coverage.

### Engineering and test infrastructure

- Performance stage reports validate the frozen calibration and B0 digest/provenance binding before measurement; when tool versions change, they rebuild a same-environment baseline from the frozen B0 source commit with the current toolchain and reject mixed comparisons.
- The 0.0.49 online documentation is generated from frozen Markdown with source-hash checks; review evidence uses the shared schema, binds current identity and rejects duplicate JSON keys, non-finite values, inconsistent result counts, dirty worktrees, SKIP, empty/nested/count-only JUnit reports, hidden failure nodes, invalid timestamps and digests with trailing newlines.
- Product tools resolve from `TC_BUILD_DIR`; toolchain manifests are strictly validated, build/manifest roots must agree, and invalid explicit overrides fail closed. Permission-negative tests drop root privileges to `nobody`, keep release-layout detached roots traversable and never skip.
- LEX fuzz uses 8×25 deterministic shards, preserves the original 200-trial sequence and reports global trial numbers; the harness now has 880/880 cases.

### Testing and release

- The suite registers 141 CTests (68 fast); full CTest 141/141, adversarial 15/15, ASan/UBSan 140/140 and closeout 51/51 pass. All 27 critical source/evidence mutants and 44 layout mutants are killed. The CI preset runs 140 after excluding the resource-heavy long-branch case.

### Status

- [v0.0.49](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.49) is released; M0a–M4 implementation is complete and G13 is PASS. See the [TC release process](docs/TC发布流程.md).

## [0.0.48]

### Delivery

- Toolchain 0.0.48 keeps language/contract versions at 0.0.46/1; G0–G12 PASS and [v0.0.48](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.48) is released.
- All four profiles use 4 KiB ELF alignment, section GC, explicit roots and `--icf=none`.
- Runtime modules and type-specific helpers are split, with independent sections for TC functions, descriptors and assembly.
- Frame tables use `D+1`; input and decimal conversion use separate 64 KiB/384 KiB arenas, with a 16 KiB token limit plus NUL.
- The real allocator aligns headers and payloads to 16 bytes, with direct unit tests and four-profile maximum-token/mixed-read coverage.
- S11 adds artifact, determinism, runtime-allocator and B1-to-final ELF/BSS size gates.

### Testing and release

- `tests/closeout.py --base <revision>` checks committed branch diffs; Release uses the latest stable release tag as its authoritative base.
- Adversarial review evidence uses a shared schema validated by `toolchain.presets` and `release.s10_audit`.
- Standard build commands select Clang explicitly; hosted ASan/UBSan and freestanding target tests are verified separately.
- The formal procedure is documented in the [TC release process](docs/TC发布流程.md), including signed evidence, master fast-forward, tagging, automatic Release and artifact verification.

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
