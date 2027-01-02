# Changelog

## [Unreleased]

### Delivery

- Froze the 0.0.54/G17 M0 v2 contract, then added conditional compilation in M0 v3 with the G17a/G17b/G17c/G17d four-gate structure, the 95-code diagnostic table and the Gate/Phase/Release Evidence model.
- Delivered M1a/G17a: source roots/packages, dotted module paths, the private `std.*` root and project/driver/diagnostic integration; the release catalog records G17a as `passed`.
- Delivered M1b/G17b: minimal enums, nominal types, CT/IR lowering, four enum diagnostics, W32/W64 and four-profile AOT parity, expanded adversarial coverage, formal source mutations, closeout validation and a Gate Evidence workflow.
- G17b signed evidence passes; annotated revision tag `gate-v0.0.54-g17b-r2` is bound to evidence commit `574c7808`, and the release catalog records G17b as `passed`.
- Delivered M2/G17c conditional compilation: closed condition environment, `cond_expr`, directive/Token selection, conditional imports, manifest/CLI condition inputs, AOT/`tc --test`/`tc-reduce` integration, original spans and four conditional diagnostics. The independent Oracle and `G17-MUT-19`–`G17-MUT-24` pass.
- G17c signed evidence passes; annotated tag `gate-v0.0.54-g17c` is bound to the evidence commit, and the release catalog records G17c as `passed`.
- Completed source modularization and agent-context budget governance: split SEM, IRGen, the project test runner, AOT driver, three backend emitters and the GDBstub; added `toolchain.source_size`, currently covering 233 C/H files with zero hard violations and an empty allowlist.
- Completed test-flow acceleration: four mutation shards, a shared `backend.perf` baseline with four profile entries, twelve frontend-memory report entries, versioned duration-weighted sharding, worktree impact analysis, resource locks/CPU scheduling, an optional Ninja/ccache/sccache preset and timing telemetry. Compiler caches stay outside semantic toolchain identity, reproducible checks inherit generator/launcher configuration, and core, gates, closeout and the static checklist all pass.
- M3–M5/G17d dynamic memory is frozen but unimplemented; the R2 formal release remains `v0.0.56`.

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
