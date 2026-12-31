# Changelog

## [Unreleased]

### Delivery

- Implemented 0.0.54 M1a/G17a: `tc.project` v2 and `--source`, ordered source-root/fd resolution, canonical package identity, dotted imports, shared/longest prefixes, legacy single-import compatibility, the private `std.*` root, and SEM/IRGen, AOT pre-scan, `tc --test`, diagnostic JSON and display-path integration; added four G17a CTests, an independent Oracle and seven formal source mutations.
- Expanded the G17a adversarial surface across hardlink/symlink identity, shared static storage, source-root budgets and first-match resolution, dangling-candidate fail-closed behavior, AOT nested-import output aliases and per-test `tc --test` isolation; fixed unused v1 implicit `src` blocking single-import programs and test pre-scan overrun/cross-test contamination.
- G17a reopen signed evidence passes; annotated revision tag `gate-v0.0.54-g17a-r2` is bound to evidence commit `9d6aabb6`, and the release catalog records G17a as `passed`.
- Froze the 0.0.54/G17 M0 v2 contract: language 0.0.54/contract 3 adds source roots, canonical package identity, dotted module paths and minimal enums. Enum `switch` uses underlying integer values, bare pointers do not promise provenance after address reuse, and G17c defines explicit heap/metadata budgets, per-profile type descriptors, internal slot generations and concrete `std.mem` APIs.
- Split G17 into G17a/G17b/G17c and M1 into parallel M1a/M1b; G17c depends only on M1a. PhaseSpec, schemas, the release catalog and `toolchain.g17_contract` now use the three-gate structure, and the 91-code diagnostic table, version constants and traceability are migrated.
- Upgraded the release model to separated Gate/Phase/Release Evidence: the catalog records immutable gate evidence references, generic semantic verification and measurement-host-report derivation are available, and single-gate/subgate revision tags are supported. Version 0.0.54 M4 does not create formal Release Evidence; the R2 endpoint does.
- Added `tests/tools/g17_evidence.py` and `tests/tools/gate_evidence.py`, which fail closed on failed evidence, missing items, dirty worktrees, wrong tags, artifact drift and forged host identity.
- Fixed the 0.0.54 G17 machine contracts: evidence accepts revision tags and distinguishes failed evidence, release catalog/evidence reject corrective tags from 0.0.54 onward, private contract schemas cover module paths, SLI, metadata and allocator constraints, and validators bind contract/provenance/closeout/tag identity.
- Closed the language 0.0.54 standard for line continuation, BOM, instruction suffixes, enum CT, diagnostic priority and EBNF/Token shape, moved internal implementation contracts to `src/CONTRACTS.md`, and aligned 0.0.54–0.0.61 gate tags, conditional N/A, release evidence, host identity, safe paths and workflow ordering.
- G16c is PASS with active evidence commit `9849e3f56884e9772332f6a8f2d0571094b5acd4` and annotated rollback tag `gate-v0.0.53-g16c-corrective-4`; the G17 prerequisite is satisfied.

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
