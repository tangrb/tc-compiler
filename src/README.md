# Compiler and toolchain implementation layout

This directory implements the target module layout from
[TC Native Compiler Design 0.0.46](../docs/designs/TC原生编译器设计说明书-0.0.46.md) §14.
Current product capabilities are summarized in the [root README](../README.md); frozen
contracts and private implementation conventions live in [CONTRACTS.md](CONTRACTS.md).

## Reading guide

| Question | Section |
| --- | --- |
| Where does a module belong? | [Module layout](#module-layout) |
| What does each implementation area own? | [Implementation areas](#implementation-areas) |
| Which version delivered a capability? | [Delivered capabilities by version](#delivered-capabilities-by-version) |
| Which tests provide evidence? | [Validation and evidence](#validation-and-evidence) |
| What rules must a change follow? | [Rules](#rules) |

## Module layout

```text
src/
  base/         assertions, version, canonical/display path context
  contract/     frozen-contract checks and zero-pass policy
  diagnostic/   closed 87-code set, generated table, first-diagnostic selection
  frontend/     input arena num lex parse module sem ct irgen mem_stats perf_stats name_hash vec string_pool
  ir/           type type_width instr operand block span region object address
                structs pointer_state asm intrinsic print linemap
  runtime/      alloc io trap profile module_loader rt_config rt_memory rt_status wide
                semantics semantics_float32 format input
  vm/           interpreter, memory, observation, GDBstub and debug ELF
  backend/
    common/     target-neutral freestanding runtime, ABI/frame/opt-report/asm-audit
    aarch64/    AArch64 emitter, AAPCS64 classifier, semihosting/PL011/PSCI platforms
    arm32/      Cortex-M7 emitter, AAPCS32 classifier, ARM EABI helpers, MPS2 platform
    riscv32/    RV32IMAFDC emitter, ILP32 classifier, compiler runtime, QEMU virt platform
  driver/       tc/tc-vm/tc-aot, profile selection, AOT driver, workspace, test runner
  project/      name validation, tc.project v1, root discovery, path binding, atomic init
```

### Pipeline and ownership

- `base/`, `contract/` and `diagnostic/` are shared infrastructure, not language pipeline stages.
- `frontend/` owns LEX/SYN/IMPORT/SEM/CT and IR finalization: source decoding, exact numeric
  conversion, parsing, module discovery, semantic analysis, CT values/cache/images and final IR.
- `ir/` owns representation, frozen instruction shapes, raw-asm/intrinsic auxiliary data,
  deterministic printing and the shared source line map.
- `runtime/` owns the shared semantic core, deterministic formatting/input, profiles and runtime seams.
- `vm/` owns reference execution, memory/object state, observation, GDB RSP and debug ELF output.
- `backend/` owns target lowering, ABI classifiers, platform instances and freestanding runtime policy.
- `driver/` owns CLI/profile selection, tool execution, artifact publication and project test running.
- `project/` owns project metadata, root/path identity and atomic initialization.

## Implementation areas

### Compiler frontend and IR

- The frontend implements UTF-8 input, exact decimal literals, comments/continuations, longest-match
  lexing, keywords/mnemonics/suffixes/annotations, EBNF parsing and flat name-carrying parse IR.
- Parse construction uses chunked tokens, four-item inline argument vectors, tagged parse unions,
  exact body/field freezes and interned retained names. Raw asm text and line spans are copied out of
  the token arena before it is released.
- SEM implements module members/namespaces/visibility, type identity and freeze, W-dependent literal
  typing, conversion/layout/instruction-shape matrices, CFG/reachability/DI, returns, call ordering,
  safety contexts and annotation validation.
- CT evaluates `const`/`static var`/local constants on demand with success/failure caching and static
  initializer images. It shares the runtime semantic core with the VM and AOT targets.
- IR finalization materializes `TcIR`/`TcUnit`/`TcBlock`/`TcInstr`, objects, constants and named
  arguments. Instruction arrays use arena-backed geometric growth while preserving the frozen
  `TcBlock` layout; retained `TcInstr *` pointers are invalidated by growth.
- `TC_FRONTEND_MEMORY_STATS` enables host-only frontend arena/copy/vector/DI counters and a private
  probe snapshot, plus G16c lookup/index operation and resource counters. It is off by default
  and does not change the product CLI or freestanding runtime.
- The 0.0.50 IR adds `TC_ASM` and private `TC_INTRINSIC`, typed auxiliary data, raw-line spans,
  managed labels, deterministic printing and source-mapped relocatable-object audit support.
  The private parser/IR interfaces are `TcParseAsm`, `TcInstrAux`, `TcAsmOperand` and `TcIntrinsicId`.

### Runtime and reference VM

- The shared runtime core implements strict/wrap integer arithmetic, division/modulo/shift
  boundaries, binary32/64 arithmetic and conversions, exact `mod`, exception priority and exact
  underflow. `runtime/wide.c` provides portable 128-bit comparisons without `__int128`.
- Deterministic scalar I/O provides six-significant-digit `%g` rendering, target integer/bool text,
  complete-token input parsing and EOF/short-read/error states.
- The reference VM implements five regions, runtime objects and field sub-objects, pointer states,
  frames/`D`, all 51 base source opcodes plus private intrinsics, mandatory traps, commit semantics
  and checked-build bounds/dangling/uninitialized detection. Raw asm is AOT-only.
- Built-in profiles cover `aarch64-linux-user`, `aarch64-baremetal`, `arm32-baremetal`,
  `riscv32-baremetal` and the W32 static profile. `usize`/`isize`, `sizeof`, `bitcast`, `trunc`,
  layout and diagnostics are W-dependent where specified.

### AOT backends and platform instances

| Target | ABI and word size | Platform/runtime seam |
| --- | --- | --- |
| AArch64 | AAPCS64, W=64 | qemu-system-aarch64 semihosting or bare-metal PL011/PSCI |
| ARM32 | AAPCS32/ILP32 softfp, W=32 | Cortex-M7 MPS2 AN500, FPv5-D F32, software F64 |
| RISC-V32 | RV32IMAFDC/ILP32 soft-float, W=32 | QEMU virt, NS16550A UART0, semihosting exit, SiFive finisher |

- All three backends cover the 51 base source opcodes, AOT-only raw asm and private-intrinsic lowering.
- AArch64 implements AAPCS64 composites, HFAs, large by-reference composites, indirect returns,
  `fnptr`/`call_indirect`, multi-size/unaligned access, reset/region/static-data layout and ICF-disabled
  ELF/flat output. The reset entry clears BSS before `tc_main`; far transfers use a local skip plus
  an unconditional transfer.
- ARM32 provides int64/float64 helpers, unaligned access, four device policies and a 1 MiB code window.
- RISC-V32 provides 64-bit divide/remainder helpers, UART framed stdin/stdout and auipc/jalr far jumps.
- Target backends share the freestanding runtime core, not lowering: each target keeps its own
  emitter, ABI classifier, startup code and linker script.

### Driver, project and debugging tools

- `tc`, `tc-vm` and `tc-aot` are the only product entry points and link the private static `tc_core`.
- `tc --init-project` creates the complete project template with identity preflight, atomic writes
  and rollback. `tc --test` provides one-level discovery/filtering, fd-anchored path resolution,
  strict sidecars, private read-only snapshots, fork workers, timeouts, bounded stream capture,
  structured results, reports and exit mapping.
- Project paths keep canonical identity separate from display text. `tc.project` v1, ordered include
  roots, default profiles and project-root-relative display paths are consumed by both compiler drivers.
- `project/manifest.c`, `project/paths.c` and `base/path.c` own manifest/root discovery and path
  binding; `driver/test_runner.c` owns project test discovery and execution.
- Observation includes IR/linemap dumps, VM traces, statistics, structured trap context, diagnostic
  JSONL and output identity/reservation guards.
- Source-level debugging includes shared JSON v3 line maps, AOT `.loc`/source comments/minimal DWARF v4,
  VM synthetic addresses, a private GDBstub and a private debug ELF writer for AArch64/ARM32/RISC-V32.
  AOT emission uses `.file`/`.asciz`/`.loc` and clang-generated `.debug_line`; static data uses `.data`.
- `vm/gdb.c`, `gdb_peer.c`, `gdb_rsp.c` and `gdb_journal.c` implement the GDBstub; `vm/debug_elf.c`
  writes the private debug ELF. GDB uses a `0700` private Unix socket, `SO_PEERCRED` on Linux,
  `getpeereid` on macOS, same-UID/GID peer authentication, `target.xml`, mandatory stdout journals,
  restricted writes, breakpoints/step/continue, monitor, extended restart and resumable stdin.
- CMake writes a build-tree `tc-toolchain.json`; `tests/toolchain.py` and `tests/run.py --exec` share
  the selected toolchain between CTest and direct scripts. Release `tc-aot` still resolves external
  tools from PATH so bundles remain relocatable.

### Command-line surface

| Area | Switches |
| --- | --- |
| Partial checks | `--syntax-only`, `--sem-only`, `--static-only` |
| Observation | `--dump-ir[=<path>]`, `--dump-linemap[=<path>]`, `--stats`, `--stats-out=<path>`, `--trace=ir,call,mem,io,trap`, `--trace-out=<path>`, `--trace-format=text|jsonl`, `--trace-limit=<n>`, `--diag-format=text|json` |
| AOT artifacts | `--emit=asm|obj|elf|flat`, `--output=<path>`, `--debug`, `--opt-report[=<path>]`, `--device=reject|read|readwrite|volatile`, `--runtime=<path>`, `--linker-script=<path>`, `--keep-temps` |
| VM debugger | `--gdb`, compatible `--gdb=0`, mandatory `--gdb-stdout-journal=<dir>`, `--gdb-allow-write`, `--gdb-elf-out=<path>` |

Partial checks never claim a valid program. A normal `tc-vm` invocation executes the reference VM;
a normal `tc-aot` invocation emits target assembly. `tc_impl_error_exit` is the only private
implementation-error mapping: OK→0, USAGE→2, IO/UNAVAILABLE/OOM→70, INTERNAL→71.

## Delivered capabilities by version

| Version | Delivered implementation scope | Primary evidence |
| --- | --- | --- |
| 0.0.47 | Split language/toolchain versions, three CLI contracts, project model/test runner, observation, diagnostics JSONL, line maps, GDBstub/debug ELF, presets/reducer and reproducible release gates | `cli.contract`, `project.*`, `t1.observe`, `t2.*`, `vm.gdb.*`, `toolchain.debug_elf`, `toolchain.g11_evidence` |
| 0.0.48 | Runtime modularization, four-profile 4 KiB alignment, section GC, explicit roots, `D+1` frames, dual arenas, 16 KiB tokens, real-allocator alignment and S11 artifact/determinism gates | `toolchain.runtime_size_*`, `toolchain.size_baseline`, `toolchain.runtime_layout`, `runtime.allocator`, `conformance.s11_*`, `determinism.s11` |
| 0.0.49 | Field/small-struct access, conservative frame analysis, call fast paths, native AArch64 F32/F64, ARM32 F32, RISC-V32 F/D and `tc-aot --opt-report` | `backend.opt_facts`, `backend.frame_analysis`, `backend.execution`, `backend.frame_abi`, `backend.float_fuzz`, `backend.report_cli`, `backend.perf` |
| 0.0.50 | AOT-only raw asm, 53 internal opcodes, 87 diagnostics, private intrinsics, three-backend lowering, raw-line debug data, source-attributed object audits and four-profile VM/AOT parity | `frontend.inline_asm`, `ir.asm_intrinsics`, `backend.inline_asm_shape`, `backend.asm_execution`, `runtime.intrinsics`, `conformance.s12_inline_asm`, `determinism.s12` |
| 0.0.51 | Release orchestration, annotated gate-tag identity/ancestry, signed candidate/ASan bundles, bounded tag-CI/ASan waits and duplicate-release rejection | `adversarial.release_workflow`, `release.s10_audit` |
| 0.0.52 M1 | Chunked tokens, SmallVec, tagged parse unions, exact body/field freezes, string interning, raw-asm ownership, consts capacity fix and per-line preflight reclamation | `frontend.memory_unit`, `frontend.memory_baseline`, `adversarial.frontend_memory`, `adversarial.mutation` |
| 0.0.52 M2 | Reachable DI candidate filtering, linear CFG, 256-candidate chunk pools, virtual diagnostic ordering, 4096/OOM priority and W64/W32 DI telemetry | `frontend.memory_di`, `frontend.memory_di_w32`, `frontend.memory_baseline`, `oom.unit`, `contract.unit` |
| 0.0.52 M3 | Lifecycle arena partitions, retained member index, per-function scratch release, stable CT results, deep IR freeze and ParseArena release | `frontend.memory_lifecycle`, `frontend.memory_baseline`, `oom.unit`, `ct.unit`, `ir.unit`, `adversarial.frontend_memory_lifecycle` |
| 0.0.52 G16a | Frozen core frontend-memory thresholds, compact analysis arenas, older-block-preserving arena release, stage-tag-bound B1/B2/B3 reports, deterministic/observational Bfa reports, strict five-iteration time checks, candidate-compiler-bound reproducible builds, W64/W32 DI, complete copy/vector telemetry, three-scale stress probes and fail-closed evidence bundle v2 with typed supplemental evidence, `time_sampling` and actual-compiler identity | `frontend.memory_baseline`, `frontend.memory_time`, `frontend.memory_reproducible`, `frontend.memory_stress`, `frontend.memory_di`, `frontend.memory_di_w32`, `frontend.memory_lifecycle`, `toolchain.frontend_memory_evidence`, `toolchain.frontend_memory_attestation` |
| 0.0.52 G16b | FM-14/FM-15 Bfa/Bfb scale reports, M4 not-applicable decision validation, Bfb/FM-14 reproducible builds, G16b evidence/attestation and dual-bundle Release verification | `frontend.memory_baseline`, `frontend.memory_reproducible`, `frontend.memory_stress`, `toolchain.frontend_memory_evidence`, `toolchain.frontend_memory_attestation`, `adversarial.release_workflow` |
| 0.0.53 G16c M1 | SEM/IRGen deterministic local-name indexes, SEM statement-to-local direct mapping, visibility/first-declaration preservation, B1 reports, 11 fixed product adversaries and three source mutants | `frontend.performance_unit`, `sem.unit`, `ir.unit`, B1 `frontend.performance_*`, `adversarial.frontend_local_index`, `adversarial.mutation` |
| 0.0.53 G16c M2 | SEM member/field indexes, SEM/retained declaration maps, CT function/declaration/local result maps, IR function/static-object maps, SEM/IRGen label indexes and filtered IMPORT conflict precheck indexes; 34 fixed product adversaries and fourteen source mutants; frozen at `7323c28918dd224bea0194378eb72227a7bc4875` | `frontend.performance_unit`, `sem.unit`, `ct.unit`, `ir.unit`, B2 `frontend.performance_*`, `adversarial.frontend_member_index`, `adversarial.mutation` |

The 0.0.52 frontend-memory stages are consolidated in
[TC-G16门禁报告-0.0.52.md](../docs/gates/TC-G16门禁报告-0.0.52.md). G16a/G16b PASS and v0.0.52 is released.
Active tags are `gate-v0.0.52-g16a-corrective-9` and `gate-v0.0.52-g16b-corrective-5`.
The G16c M0–M2 status, evidence entry points and limits are in
[TC-G16c门禁报告-0.0.53.md](../docs/gates/TC-G16c门禁报告-0.0.53.md).

The 0.0.50 intrinsics registry uses only TC core types; helper calling conventions are implementation
details, not ABI contracts. Raw-asm directive boundaries cover labels, statement separators and block
comments, and object-symbol audits distinguish raw-asm and compiler origins.

## Validation and evidence

### Current suite

- The default build registers 170 CTests, including 90 fast tests. The optional
  frontend-memory statistics build registers 184 CTests.
- Closeout runs 2 automation gates and 51 closing checks: 48 reuse identity-matching CTest evidence
  and three independent audits run in parallel.
- G0–G16b are PASS; versions 0.0.48 through 0.0.52 are released.
- G16c M0 is frozen with 40 scale fixtures, 17 semantic-boundary fixtures, 80 B0 reports, 15 formal thresholds, 24 hotspot wiring checks and
  commit binding. M1 SEM/IRGen local indexes are implemented and M2 member/field/CT/IR/label maps are frozen at
  `7323c28918dd224bea0194378eb72227a7bc4875`;
  the dynamic AOT source-file table remains M3 work, and G17 remains blocked until G16c passes.
- B2 wall-clock observations are mixed: lookup-dense large fixtures improve by 3.35–3.60x, while
  29 of 40 fixtures regress. Time remains observational and requires paired M4/Bfc validation.
- G16c M2 adversarial coverage passes 34 product adversaries and fourteen M2 source mutants;
  the complete adversarial selection passes 26/26 (25 entries plus one fixture setup), and all
  96 registered source/evidence mutants are killed.
- Current gate contracts require exact rollback-tag/evidence-commit binding, include long-branch
  log/JUnit evidence in the signed G16a/G16b bundles, default CI token permissions to read-only, and
  fail closed when an AOT workspace directory is replaced. `release.layout` covers symlinked-TMPDIR
  path redaction.
- `vm.gdb.protocol` currently runs 452 checks.

### Evidence entry points

| Area | Entry points |
| --- | --- |
| Core units | `contract.unit`, `frontend.unit`, `frontend.memory_unit`, `sem.unit`, `ct.unit`, `ir.unit`, `runtime.unit`, `runtime.allocator`, `vm.unit`, `aot.unit`, `oom.unit` |
| Observation/debugging | `t1.observe`, `t2.debug`, `t2.gdb`, `t2.gdb.arm32`, `t2.gdb.riscv32`, `gdb_journal.unit`, `gdb_rsp.unit`, `vm.gdb.protocol`, `vm.gdb.semantics`, `vm.gdb.e2e`, `toolchain.debug_elf` |
| Toolchain/release | `toolchain.presets`, `toolchain.reduce`, `toolchain.g11_evidence`, `toolchain.diag_json`, `release.t6_repro`, `release.s10_audit` |
| Runtime size/layout | `toolchain.runtime_size_fixtures`, `toolchain.size_baseline`, `toolchain.runtime_layout`, `toolchain.arena_prototype`, `conformance.s11_artifact`, `conformance.s11_runtime_alloc`, `determinism.s11` |
| Backend efficiency | `toolchain.backend_efficiency_*`, `backend.opt_facts`, `backend.frame_analysis`, `backend.report`, `backend.execution`, `backend.asm_shape`, `backend.frame_abi`, `backend.float_fuzz`, `backend.report_cli`, `backend.perf` |
| Inline asm/intrinsics | `toolchain.inline_asm_fd`, `toolchain.inline_asm_m0a`, `toolchain.inline_asm_b0`, `frontend.inline_asm`, `ir.asm_intrinsics`, `backend.inline_asm_shape`, `backend.asm_execution`, `runtime.intrinsics`, `conformance.s12_inline_asm`, `determinism.s12`, `adversarial.inline_asm` |
| Frontend memory/G16 | `toolchain.frontend_memory_contract`, `toolchain.frontend_memory_fixtures`, `toolchain.frontend_memory_evidence`, `toolchain.frontend_memory_attestation`, `frontend.memory_unit`, `frontend.memory_di`, `frontend.memory_di_w32`, `frontend.memory_lifecycle`, `frontend.memory_baseline`, `frontend.memory_time`, `frontend.memory_reproducible`, `frontend.memory_stress`, `adversarial.frontend_memory`, `adversarial.frontend_memory_lifecycle` |
| Frontend performance/G16c | `toolchain.frontend_performance_contract`, `toolchain.frontend_performance_fixtures`, `frontend.performance_unit`, `frontend.performance_scale`, `frontend.performance_time`, `frontend.performance_reproducible`, `adversarial.frontend_local_index`, `adversarial.frontend_member_index`, `adversarial.frontend_performance`, `adversarial.mutation` |

### Harness, determinism and performance

- The harness reads process relationships through Linux procfs or cached macOS libproc bindings,
  with a `ps` fallback. Case and cleanup deadlines are independent; process/watcher joins are bounded
  and cleanup failure fails closed.
  `harness.selftest_stress` and `adversarial.harness_timeout` cover high-load timing, PID reuse and
  snapshot failure.
- Harness, determinism, size/layout, S9/S10 and ABI-fuzz scripts support ordered bounded `--jobs`
  parallelism. Mutation audits use targeted incremental builds and verify that the mutant artifact changed.
- `TC_TEST_METRICS=1` enables observational timing/subprocess counters. Time and RSS are not gate thresholds.
- `tests/acceptance.py` provides deterministic sharding, identity-bound resume and JSON/JUnit evidence.
  `tests/closeout.py` reuses matching gates/closeout evidence and supports interruption-safe resume.
- `tests/tools/performance_baseline.py` records compilation, artifact size, VM/QEMU execution and
  child-process RSS high-water marks without imposing timing or memory thresholds.
- `tests/tools/runtime_size_baseline.py` and `tests/tools/arena_capacity_check.py` provide the
  independent size/dependency and host allocator probes. `tests/tools/g11_evidence.py`,
  `tests/tools/acceptance_bundle.py`, `tests/tools/acceptance_report.py` and
  `tests/tools/test_impact.py` provide release evidence, bundle verification, telemetry and PR selection.
  `tests/tools/tc_reduce.py` backs `toolchain.reduce`; `toolchain.performance_baseline` is the CTest entry.
- Product tools resolve from `TC_BUILD_DIR`; permission-negative tests drop root privileges to `nobody`.
  Closeout supports `--base <revision>`, `--phase static` and `--no-reuse-gates` for focused, resumed
  or raw gate runs. S1 sharding is covered by `determinism.s1_runner`.
- Adversarial coverage includes independent arithmetic/diagnostic/pointer oracles, filesystem identity
  attacks, release-workflow and evidence-integrity negatives, 44 layout mutants and 96 critical
  source/evidence mutants.
- Release gates require SHA-pinned actions, read-only default permissions, no `pull_request_target`
  or fail-open steps, commit-bound evidence queries and identity-scoped candidate cleanup.
  `UBScan` is not a repository workflow; UBSan is part of the `ASan` workflow.

## Rules

### Module boundaries

- Keep target-independent `frontend/`, `ir/`, `runtime/` and `vm/` separate from target-specific backends.
- Each source file has one owner. Do not create a second diagnostic table, profile instance or opcode set.
- The private `tc_core` target is not installed and exposes no public API/ABI. Do not reintroduce a C
  host public library, embedding API, host ABI or AOT embed mode.
- Source comments explain code, cite standard/design clauses or state self-contained facts. Do not
  cite stage numbers, gate records, test plans or audit findings; test-case ids belong to tests.

### IR and CT

- Parse IR is not frozen final IR. SEM resolves source names/type syntax and field paths, owns the
  frozen type table and passes frozen facts plus CT results to `frontend/irgen.c`.
- `frontend/parse.h` keeps the parse-only `TcFieldRef` shape; SEM replaces it with final IR field paths.
- Do not add source names to frozen `TcOperand`/`TcInstr`. Final-IR growth invalidates retained
  instruction pointers; `TcBlock.n` remains the logical count.
- CT runs only after SEM is clean. It owns `analysis->ct`; IR finalization owns `analysis->ir`.
  After type-table freeze, only read-only `tc_type_*_find` lookups are allowed, never interning.

### Runtime and targets

- The runtime semantic core is shared with CT and all AOT targets. CT maps runtime trap kinds to
  `TC_CE_CONST_*`; it does not keep a second arithmetic implementation.
- The AArch64 backend consumes the same frozen `TcIR` as the VM and never re-parses source or
  rewrites the type table. In-region object offsets match the VM; absolute region bases are a
  platform/loader choice.
- Values are allocated on the stack with a fixed temporary-register set. Unsupported IR is rejected
  before any bytes are emitted.
- Both 32-bit and 64-bit targets are in scope. Word-size-sensitive semantics, layout, constants and
  diagnostics must handle both profiles explicitly.

### Host and toolchain

- Host code uses strict C11 and POSIX 2008. Feature-test macros are translation-unit local;
  `realpath` users define `_XOPEN_SOURCE=700`, and Linux `_GNU_SOURCE` is limited to
  `getauxval(AT_EXECFN)`.
- Checked arithmetic, bit length, signed shifts, wide comparisons and temporary-file publication
  use portable C11/POSIX code. Compiler extensions are limited to format attributes, frozen runtime
  section attributes and target-seam inline assembly.
- `driver/aot_workspace.c` owns private AOT temporary-directory/file lifecycle and identity-checked
  cleanup; `aot_driver.c` owns tool execution and artifact publication.
- Platform seam files own console/termination policy; the shared runtime core owns object checks,
  device-policy mapping and deterministic I/O.

### Resource and safety limits

- Documented limits are 4 MiB source, 16 KiB token, 64 MiB CT constant image, 256 type/block nesting
  levels, 8192 modules, 256 import depth and 4096 diagnostics. Exceeding them returns
  `tc_error_internal` (exit 71), never a language diagnostic.
- Layout, frame, temporary and argument-copy arithmetic is checked before VM access or artifact publication.
- `tc --test` caps each binary sidecar at 64 MiB. GDB accepts only same-UID/GID peers on Linux and
  macOS private Unix sockets.
- VM frame storage is host-backed but addressed in the profile frame region. AOT additionally
  enforces `frame_total*(D+1) <= stack_size`; ARM32 has a 1 MiB code window. A 30000-instruction
  far-branch regression is covered, while larger functions depend on host/toolchain resources.
- Synthetic `tc_ir_pc` is a 64-bit `uint64`; architecture `pc` remains `code_ptr` (64-bit AArch64,
  32-bit ARM32/RISC-V32). ARM/RISC-V Z0 kind=2 is accepted; ARM clients need
  `set arm force-mode thumb`.

## References

- [Current capabilities](../README.md)
- [Frozen contracts and implementation conventions](CONTRACTS.md)
- [Test index and reproduction commands](../tests/README.md)
- [Gate status](../docs/gates/README.md)
- [0.0.46 native compiler design](../docs/designs/TC原生编译器设计说明书-0.0.46.md)
- [0.0.50 language standard](../docs/standards/TC语言及编译器标准-0.0.50.md)
