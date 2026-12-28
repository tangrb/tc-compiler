# Changelog

## [Unreleased]

### Delivery

- Added 0.0.53/G16c for compile-performance architecture and algorithmic complexity, and made it a mandatory prerequisite for G17 standard-library implementation. R1/`v0.0.52` remains unchanged.
- Completed G16c M0–M2: froze 40 scale fixtures, 17 semantic-boundary fixtures, B0 reports, 15 formal thresholds and the PhaseSpec; implemented SEM/IRGen local indexes, SEM member/field/declaration maps, CT function/declaration/local maps, IR function/static-object maps, label indexes and IMPORT conflict prechecks. M2 is frozen at `7323c28918dd224bea0194378eb72227a7bc4875`.
- M2 passes 40 B2 deterministic_core reports and all 11 stage thresholds; 34 product adversaries, 14 M2 source mutants and all 96 registered source/evidence mutants pass.
- Full CTest passes 184/184, the adversarial selection passes 26/26 (25 adversarial entries plus one fixture setup), focused ASan/UBSan passes 7/7 and closeout static checks pass 51/51.
- The dynamic AOT source-file table remains M3 work; M4 completes paired performance validation, formal mutation evidence and the G16c gate.

## [0.0.52]

### Delivery

- Delivered frontend-memory optimization, private statistics builds, deterministic fixtures/PhaseSpec/schemas, parse hot-spot reduction, SEM DI sparsification and frontend lifecycle partitioning.
- G16a/G16b PASS with active annotated tags `gate-v0.0.52-g16a-corrective-9` and `gate-v0.0.52-g16b-corrective-5`; [v0.0.52](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.52) is released.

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
