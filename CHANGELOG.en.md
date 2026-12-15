# Changelog

## [0.0.50]

### Specification and design

- Froze the 0.0.50 standard, design and development test plan: AOT-only raw asm, 52 source opcodes, 53 internal IR opcodes, 87 diagnostic codes and the private runtime-intrinsics boundary.
- Defined the raw-asm directive, label, symbol, section, debugging and file-access boundary, froze the closed lexical rules for unmanaged labels, numeric-label definitions/references and symbol assignments, and specified pure-output zeroing, the resultless `TC_ASM` IR model, `imm`, ABI, register, floating-point-state and intrinsic result/terminator contracts.
- Converged the intrinsics registry on TC core types (`ptr<uint8>`/`usize`/`void`); helper calling conventions remain implementation details. Added `TC_CE_ASM_SYMBOL`, hardened directive rejection after labels, statement separators and block comments, and made object-symbol audits distinguish raw-asm from compiler origins.
- Removed internal duplication and redundant emphasis from the standard, and established the standard as the sole normative authority over design, implementation contracts and test plans.
- Required raw-asm floating literals to use the `0.5` form; both `.5` and a lone `.` are rejected as dot-symbol candidates, and external-symbol descriptor names must be unique.
- The FD executable gate and M0a toolchain review pass: schema 2 is generated from 50 cases and 135 real source/descriptor files with sidecars, covers 100 structural requirements, validates semantic expectations, diagnostic positions, import closure and external-symbol stubs, and drives eight toolchain descriptors from the M0a probe. The probe fixes GLOBAL UND `$d` classification and independently observes RISC-V PASS/FAIL. M0a evidence records the commit, tool versions and artifact digests and is uploaded by CI.
- M0b is complete: `TcParseAsm`, `TcInstrAux`, `TcAsmOperand`, `TcIntrinsicId`, raw-line linemap fields, 53-opcode/87-diagnostic/10-entry registry tables and a reproducible four-profile B0 are in place. Eight product suites are registered as WILL_FAIL skeletons; the old implementation fails as expected without changing the existing acceptance set or lowering.
- Expanded M0b adversarial review with `adversarial.inline_asm_m0b`: B0 identity/report/baseline/M0a drift, unique WILL_FAIL registration, sidecar identity and expected old-implementation failure reasons. Full CTest 155/155, adversarial 18/18 and closeout 51/51 pass.
- M1 frontend is complete: raw-asm scanning, contextual keywords, target/VM/safety/CT checks, operand/clobber/label/symbol/effect SEM, seven asm diagnostics, raw-line spans and DI checks. `frontend.inline_asm` covers 113 frozen subcases plus 29 expanded adversarial samples; full CTest 155/155, adversarial 18/18 and focused ASan/UBSan 5/5 pass.
- M2 IR/linemap is complete: `TC_ASM` lowering, aux/operand/object IDs, field subobjects, managed labels, canonical 64-bit immediates, IR freeze/validation, deterministic printing and multi raw-line linemap. `ir.asm_intrinsics` covers 51 valid fixtures, field outputs, negative immediates, a 256-label scale case and determinism; full CTest 155/155, adversarial 18/18 and focused ASan/UBSan 4/4 pass.
- M3 backends are complete: all three backends implement operand allocation, clobber save/restore, base restoration, raw-line debug information, source-mapped object audit, private external-symbol test injection and fail-closed toolchain handling. `backend.inline_asm_shape`, `backend.asm_execution`, `conformance.s12_inline_asm`, `determinism.s12` and `adversarial.inline_asm` are real suites; full CTest 155/155, adversarial 18/18 and focused ASan/UBSan 11/11 pass.

- M4 intrinsics/integration is complete: core read/write/writeln/trap/platform-exit lower to `TC_INTRINSIC`, write uses zero-extended `uint64` bit patterns, VM/AOT agree across four profiles, all 12 frozen intrinsic-IR subcases execute, reserved heap IDs are rejected, and top-level `br_if` EOF paths emit an explicit platform exit. Full CTest 157/157, adversarial 19/19, focused ASan/UBSan 8/8 and closeout 51/51 pass; G14 PASS.
- Fixed raw-asm diagnostic classification for statement-prefix `.5`/lone `.`, first-invalid-byte/token positioning on malformed `end` lines, and source classification of raw `.L*` object symbols, with frozen-fixture and adversarial regressions.

### Release-gate hardening

- Fixed POSIX declarations for strict Clang C11/Linux builds, added and tracked the inline-asm external-symbol stubs, and made CI fail immediately when required tools are missing.
- Closed raw-asm literal-pool allowlist and mapping-symbol audit bypasses, added ELF REL addend handling, indexed raw-line/label/range/token lookups, and added scale regressions. Mapping-token scanning now distinguishes code from comments/strings to avoid false positives on legal literal pools.
- Corrected AOT observation-cleanup error domains and mutation-kill classification; environment B0 now calibrates upward from frozen iterations against the current toolchain with complete provenance. Final validation passes full CTest 157/157, adversarial 19/19, focused ASan/UBSan 10/10 and closeout 51/51.

### Test infrastructure

- CTest generates a default resource specification and uses `TC_TEST_JOBS` to bound nested parallelism; internally parallel tests request the corresponding CPU slots.
- The unified acceptance runner supports single-process CTest scheduling, explicit shards, historical timing weights, identity-bound resume, JUnit/JSON evidence, timeout classification and fail-closed aggregation.
- `tests/closeout.py` keeps 51 closing obligations: 48 reuse identity-matching CTest evidence and three independent audits run in parallel. It supports `--phase all|gates|static` and interruption-safe resume.
- CI now uses PR impact analysis, a full Linux candidate matrix and macOS host smoke tests. An independent `GDB Evidence` workflow produces signed evidence without rerunning full CI.
- CI/ASan produce signed candidate/ASan acceptance bundles for pushes/tags. Release verifies same-commit bundles and runs only release-only long-branch, branch-diff and release-audit checks.
- Added a PR impact analyzer and nightly workflow. Shared contracts, CMake, test infrastructure and workflow changes select the full suite; performance, long-term, long-branch and extended fuzz runs stay outside PR/release critical paths.
- `toolchain.backend_efficiency_perf` and `runtime.intrinsics` now use bounded parallelism. Profile parallelism for `backend.perf` was reverted because it provided no benefit.
- Added acceptance timing reports with percentiles and infrastructure-timeout calibration suggestions; semantic deadlines and performance thresholds remain unchanged.
- Differential execution now terminates the whole QEMU process group and reaps inherited pipes on timeout, preventing mutation tests from hanging after their work is complete.

## [0.0.49]

### Delivery

- Delivered field access, small-struct copies, frames/calls, AArch64 F32/F64, ARM32 F32 and RISC-V32 F/D fast paths; ARM32 F64 remains software-implemented.
- Language, contract, 51 source opcodes, 80 diagnostic codes, public ABI and platform mapping are unchanged.
- G13 PASS; [v0.0.49](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.49) is released.

### Validation

- Full CTest 141/141, adversarial 15/15, ASan/UBSan 140/140 and closeout 51/51 pass.
- All 27 critical source/evidence mutants and 44 layout mutants are killed.

## [0.0.48]

- Delivered four-profile 4 KiB alignment, section GC, explicit roots, runtime modularization, `D+1` frames, dual arenas, real-allocator alignment and S11 artifact/determinism gates.
- Language and contract remain 0.0.46/1; G12 PASS and [v0.0.48](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.48) is released.

## [0.0.47]

- Delivered the project model, development/debugging toolchain, shared line maps, diagnostic JSONL, VM GDB stub, debug ELF, unified test runner and reproducible release gates.
- Language and contract remain 0.0.46/1; G0–G11 PASS and [v0.0.47](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.47) is released.
