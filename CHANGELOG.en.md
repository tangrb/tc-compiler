# Changelog

## [Unreleased]

### Delivery

- Added 0.0.53/G16c for compile-performance architecture and algorithmic complexity, shifted the former 0.0.53–0.0.60 roadmap to 0.0.54–0.0.61, and made G16c a mandatory prerequisite for G17 standard-library implementation. R1/`v0.0.52` remains unchanged.
- Completed the 0.0.53/G16c M0 freeze with 40 scale fixtures, 17 semantic-boundary fixtures, 80 B0 deterministic/observational reports, private operation/index-resource counters, 15 formal thresholds, 24 hotspot wiring checks, PhaseSpec commit binding and contract/adversarial CTests. Product indexes are implemented through M2; the dynamic AOT source-file table remains M3 work.
- The G16c M0 candidate passes full CTest 182/182 and closeout 51/51.
- Completed G16c M1 with SEM/IRGen local-name indexes, the SEM statement-to-local direct map, visibility/first-declaration regressions and B1 reports; `FP-CALL-40` records 221,136 local lookup operations against the frozen limit of 4,842,817.
- G16c M1 adversarial coverage includes 11 local-index product cases and three source mutants; the full adversarial CTest run passes 25/25.
- Completed G16c M2 with SEM member/field indexes, SEM/retained declaration maps, CT function/declaration/local result maps, IR function/static-object maps, SEM/IRGen label indexes and filtered IMPORT conflict precheck indexes. Forty B2 deterministic_core reports and all 11 stage thresholds pass.
- Added `adversarial.frontend_member_index` with 17 product cases and five M2 source mutants covering member/field/CT/IR/label maps, duplicates, import/local conflicts, multi-module identity, valid field access, forward labels and forced hash collision/growth.
- G16c M2 full regression passes: CTest 184/184, adversarial CTest 26/26, registered source mutants 87/87, focused ASan/UBSan 7/7 and closeout static checks 51/51.
- B2 wall-clock observations are mixed: lookup-dense large fixtures improve by 3.35–3.60x, while 29 of 40 fixtures regress. Time remains observational and requires paired M4/Bfc validation and fixed-overhead optimization.

## [0.0.52]

### Delivery

- G16b closeout tooling: `frontend.memory_baseline` now emits FM-14/FM-15 Bfa/Bfb reports, with M4 N/A decision validation, Bfb/FM-14 reproducible builds, G16b evidence/attestation and dual-bundle CI/Release verification. G16b PASS and v0.0.52 is released.
- Added the `TC-0.0.52-M4-NA.json` conditional record required by the Release gate, bound to the G16b gate report and PhaseSpec.
- Candidate acceptance bundles now merge isolated macOS `frontend.memory_time` host evidence so Release verification sees the complete ctest item set.
- Release verification excludes sanitizer-unsupported `frontend.memory_reproducible` only for the ASan bundle; candidate bundles still require the complete item set.
- Acceptance now defaults to itemized CTest execution with per-item checkpoints, a soft time budget and identity-bound resume, preventing external timeouts from discarding batch progress.
- CI experiment: reuse Linux/macOS/ASan builds through SHA-256-verified archives that preserve executable modes, run core/gates as matrix shards with same-identity aggregation, and reuse core evidence across the closeout job; signed candidate/ASan/G16a/G16b bundles and Release gates remain unchanged.
- Core runtime optimization: split core into four correctness and four evidence shards, parallelize `backend.perf` by profile, frontend stress by fixture and preflight by stdio case while preserving report order.
- CI wall-clock budget: pin heavy evidence lanes, run PR full fallback as one CTest batch, combine the macOS build, host smoke, long-branch evidence and G16 preparation in one job, overlap G16 reports/stress/reproducible/ASan preparation, and keep the final G16 job to signed bundling; core/evidence/gates now have soft budgets and timing reports, with full test verification available through `workflow_dispatch`.
- CI evidence boundaries: Linux statistics builds are Release; Linux core excludes the macOS-B0-toolchain-bound `frontend.memory_time`, while macOS produces isolated acceptance evidence that Linux validates against the macOS build artifact before merging it into the G16a/G16b bundles. ASan core excludes `frontend.memory_reproducible`, which requires a non-sanitizer Release candidate. Formal time and reproducible evidence remain covered by macOS G16 preparation and non-sanitizer local builds.
- macOS CI capacity: build, host and G16 preparation now share one macOS job to avoid repeated GitHub hosted macOS arm64 runner acquisition; the final bundle is assembled, attested and uploaded on Linux while overlapping the Linux matrix.
- macOS local verification: add `macos-dev`/`macos-dev-full` presets and `tests/run.py --parallel`, defaulting fast runs to at most four CTest jobs and full runs to two because additional QEMU concurrency contends for resources; CI macOS host smoke now uses parallel CTest as well.
- Delivered 0.0.52 frontend-memory optimization: a private statistics build, deterministic fixtures/PhaseSpec/schemas, parse hot-spot reduction and SEM DI sparsification, without changing the default product CLI, language semantics, frozen IR or target runtime.
- Delivered 0.0.52 M3 lifecycle work: separate compilation/SEM/function/CT/IR-builder/frozen-IR arenas, publish retained member indices, deep-freeze IR ownership and release scratch/ParseArenas after their last consumers.
- Delivered 0.0.52 G16a: compact analysis arenas, 512 KiB/1 MiB/4 MiB stress tests and a fail-closed G16 evidence-bundle tool. The active annotated tag is `gate-v0.0.52-g16a-corrective-9`; G16a PASS and v0.0.52 is released. The existing `gate-v0.0.52-g16a` still points to ancestor `f3dcee3`.
- 0.0.52 G16a: arena release preserves older blocks, the time gate runs strictly only in non-sanitizer `--time-only` mode with frozen five-iteration sampling, reproducible builds bind the actual CMake compiler and candidate probe, `parse_other`/IR copied-byte telemetry is corrected, and W32 DI is automated.
- Fixed duplicate diagnostic virtual sequence numbers across functions with a private structured ordering key while preserving the frozen `TcDiagnostic` layout.
- Upgraded G16 evidence to v2 with fail-closed stage tag/commit, source/binary/actual-compiler/toolchain identity, threshold recomputation, strict JUnit, structured mutation records, typed stress/reproducible/ASan evidence, `time_sampling`, closeout logs/JUnit and an independent pass decision; added strict time-threshold, candidate-bound reproducible-build and W32 DI CTests.
- ASan/UBSan frontend-memory gates skip time-only wall-clock reports, sample baseline reports once and use a longer CTest timeout so sanitizer overhead cannot cause false timeouts.
- G16a evidence and security-workflow hardening: require exact rollback-tag/evidence-commit binding, include isolated long-branch log/JUnit evidence in the signed G16a/G16b bundles, default CI token permissions to read-only, record AOT workspace parent-fd/leaf/directory identity with fail-closed replacement handling, and cover symlinked-TMPDIR path redaction in `release.layout`.
- G16a corrective gate tag: when an immutable tag points at an older candidate, the PhaseSpec, evidence schema, generator, validator and release audit consistently use the active corrective tag without moving or rewriting the old tag.
- ASan CI dependency installation now has a 15-minute step timeout, bounded apt network timeouts and retries; the gates shard job timeout is 30 minutes to avoid hosted-runner network stalls cancelling the gate.

### Verification

- FM-00 Bfa: parse peak 23,263,216 B, SEM peak 4,512,992 B and CLI peak 49,412,080 B; copied bytes are down 64.46% from B0 and FM-SMALL remains 196,608 B.
- The statistics build registers 175 CTests, 79 critical source/evidence mutants and 82 frontend-memory fail-closed checks; G16a/G16b evidence bundle v2 validates schema, stage identity, typed supplemental evidence and per-file hashes.
- Local Homebrew Clang statistics-build verification on the current branch passes: 175/175 CTests, 51/51 closeout checks, 79/79 critical source/evidence mutants, 82 frontend-memory fail-closed checks, 8/8 focused ASan/UBSan checks (plus one fixture setup) and 419 release-workflow adversarial checks.
- G16b PASS: FM-14/FM-15 Bfa/Bfb thresholds, M4 N/A, Bfb/FM-14 reproducible builds, G16b evidence/attestation and dual-bundle Release verification all pass.
- G16a/G16b PASS; branch/tag CI/ASan, signed G11 evidence, the Release gate, both platform builds and Publish all succeeded. [v0.0.52](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.52) is released.

## [0.0.51]

### Delivery

- Hardened release orchestration: the Release gate waits for successful tag CI and ASan runs with a bounded timeout, candidate bundles depend on the macOS host job, and already-published releases are rejected before rebuild or asset replacement.
- The Release gate validates annotated gate tags, requires the gate commit to equal and be an ancestor of the final candidate, queries Releases directly by tag, and permits draft recovery only through manual dispatch.
- Bumped the toolchain version to 0.0.51, pointed SIGNER_REF at `tc-0.0.51`, and updated the release audit to validate the current version, G15 record and frozen status.
- ASan options now come from a shared platform-aware script: Linux enables leak detection, macOS disables it automatically, and unsupported platforms fail closed.
- Established the versioned roadmap and stage-document structure with G16a/G16b, G19a/G19b and G23a/G23b subphases, gate tags and the R0–R4 release trains. The current roadmap extends to 0.0.61; see Unreleased and the development goal plan for the current version mapping.
- Added detailed designs, development test plans and acceptance criteria for each stage. Fixed-buffer and string standard libraries, core arrays, core strings/literals, source-level C FFI, general concurrency and SSA/regalloc/inlining stay outside the mainline.

### Verification

- Full CTest 158/158, adversarial 20/20, ASan core 137/137, ASan gates 21/21, closeout 51/51 and 257 release-workflow adversarial checks pass.
- G15 PASS; branch CI/ASan, signed G11 evidence, the Release gate, both platform builds and Publish all succeeded. [v0.0.51](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.51) is released.

## [0.0.50]

### Delivery

- Froze the 0.0.50 standard, design and development test plan: AOT-only raw asm, 52 source opcodes, 53 internal IR opcodes, 87 diagnostic codes and the private runtime-intrinsics boundary.
- Implemented the raw-asm frontend, IR/line maps, three-backend lowering, private external-symbol allowlists, source-attributed pre-link object audits, literal-pool/mapping-symbol/ELF REL addend handling, raw-line debug information and determinism.
- Implemented private read/write/writeln/trap/platform-exit intrinsics, four-profile VM/AOT parity, zero-extended `uint64` write bit patterns, reserved heap-ID rejection and explicit top-level conditional exit.
- Hardened release gates: strict Clang C11/POSIX builds, tracked inline-asm fixture checks, fail-fast CI tool checks, indexed raw-line/label/range/token lookups with scale regressions, observation-cleanup error domains, mutation-kill classification and upward-only performance environment-B0 calibration. The release process now fast-forwards master before collecting signed G11 evidence and audits step order, the current standard link and test counts. Acceptance-bundle verification normalizes the build directory to an absolute path so Release-gate and CI closeout item IDs cannot drift.
- Hardened implementation boundaries: non-wrapping layout/frame/argument-copy arithmetic, VM field-range checks, import and diagnostic budgets, linear duplicate detection, binary test-sidecar limits, and same-UID/GID GDB peer-credential authentication.
- ARM32 lowers non-trapping add-zero identities by moving the value directly, removing scalar-helper calls from field hotspots; GDB gains a private peer-decision module, dropped-identity self-checks and a privileged CI cross-user rejection gate.
- Fixed undefined behavior in `tc --test` when an empty `tests/` directory passed a null name array to `qsort`, added a regression, and synchronized GDB Unix-socket documentation and CLI help.
- `tc --test` now rejects non-directory `tests` roots and socket entries instead of silently running zero tests; replacement between root inspection and open fails closed.

### Validation

- Full CTest 158/158, adversarial 20/20, focused ASan/UBSan 12/12 and closeout 51/51 pass; clean-checkout builds and fixture validation pass.
- G14 PASS and the 0.0.50 branch closeout is complete; [v0.0.50](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.50) is released.

### Test infrastructure

- CTest generates a default resource specification and uses `TC_TEST_JOBS` to bound nested parallelism; internally parallel tests request the corresponding CPU slots.
- The unified acceptance runner supports single-process CTest scheduling, explicit shards, historical timing weights, identity-bound resume, JUnit/JSON evidence, timeout classification and fail-closed aggregation.
- `tests/closeout.py` keeps 51 closing obligations: 48 reuse identity-matching CTest evidence and three independent audits run in parallel. It supports `--phase all|gates|static` and interruption-safe resume.
- Fixed a macOS concurrency race in the CLI PTY helper that closed the slave before stdout was drained, and added a 64-way concurrent `tc --help` regression.
- CI uses PR impact analysis, a full Linux candidate matrix and macOS host smoke tests. The independent `GDB Evidence` workflow produces signed evidence, and CI/ASan produce candidate/ASan acceptance bundles for pushes/tags.
- nightly independently runs performance, long-term, long-branch and extended fuzz suites; acceptance telemetry remains observational and does not change semantic deadlines or performance thresholds.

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
