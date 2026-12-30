# Changelog

## [Unreleased]

### Delivery

- Refined the 0.0.54 planning draft: language 0.0.54/contract 3 adds source roots, canonical package identity, dotted module paths and minimal enums; G17 is split into G17a/G17b/G17c, with PhaseSpec, schemas, release catalog and `toolchain.g17_contract` synchronized to the three-gate structure and a 91-code diagnostic target.
- Added the release catalog, Release Evidence manifest and independent `release-evidence.yml`: formal release tags are restricted to registered train endpoints, and the final candidate binds all gates, CI/ASan/G11, host matrix and artifact hashes. Release Evidence dispatches candidate CI/ASan and can select a dedicated macOS runner through `TC_RELEASE_MACOS_RUNNER`. It creates the tag and publishes without rerunning full CI/ASan for the tag. Starting with 0.0.54, milestone and corrective tags are no longer created.
- Added 0.0.53/G16c for compile-performance architecture and algorithmic complexity, and made it a mandatory prerequisite for G17 standard-library implementation. R1/`v0.0.52` remains unchanged.
- Froze G16c M0–M3 with rollback point `m3-v0.0.53`: delivered the compile-performance architecture, deterministic fixtures/reports and frontend indexes; all three backends now share a dynamic ordered source-file table and deterministic hash, the fixed 256-file limit is removed, and 255/256/257 artifact boundaries, trap/location references, OOM/cleanup and product adversaries are covered.
- Implemented M4 Bfc scale/fit and paired reports, formal `G16c-MUT-01`–`G16c-MUT-16` evidence, and fail-closed G16c evidence-bundle generation/validation. G16c is PASS on clean candidate `e621cff2`, with annotated rollback tag `gate-v0.0.53-g16c`; the G17 prerequisite is satisfied.
- Extended CI/Release with G16c host-bound performance evidence, B1–Bfc reports, formal mutations and ASan bundle assembly, plus R2 cross-version gate-tag/N/A validation.

## [0.0.52]

### Delivery

- Delivered frontend-memory optimization, private statistics builds, deterministic fixtures/PhaseSpec/schemas, parse hot-spot reduction, SEM DI sparsification and frontend lifecycle partitioning.
- G16a/G16b PASS; [v0.0.52](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.52) is released.

## [0.0.51]

### Delivery

- Delivered release orchestration and safety hardening: annotated gate-tag identity checks, direct Release lookup, manual draft recovery, bounded tag CI/ASan waits, macOS host dependency and duplicate-release protection.
- G15 PASS; [v0.0.51](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.51) is released.

## [0.0.50]

### Delivery

- Froze and delivered AOT-only raw asm, 52 source opcodes, 53 internal IR opcodes, 87 diagnostic codes and the private runtime-intrinsics boundary.
- G14 PASS; [v0.0.50](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.50) is released.

## [0.0.49]

### Delivery

- Delivered field access, small-struct copies, frames/calls, AArch64 F32/F64, ARM32 F32 and RISC-V32 F/D fast paths; ARM32 F64 remains software-implemented.
- G13 PASS; [v0.0.49](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.49) is released.

## [0.0.48]

### Delivery

- Delivered four-profile 4 KiB alignment, section GC, explicit roots, runtime modularization, `D+1` frames, dual arenas and S11 artifact/determinism gates.
- G12 PASS; [v0.0.48](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.48) is released.

## [0.0.47]

### Delivery

- Delivered the project model, development/debugging toolchain, shared line maps, diagnostic JSONL, VM GDB stub, debug ELF, unified test runner and reproducible release gates.
- G0–G11 PASS; [v0.0.47](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.47) is released.
