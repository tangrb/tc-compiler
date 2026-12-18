# Compiler and toolchain implementation layout

This directory is the **target module layout** from
[TC Native Compiler Design 0.0.46](../docs/designs/TC原生编译器设计说明书-0.0.46.md) §14.
Implemented: the private `tc_core` library, the `tc`/`tc-vm`/`tc-aot` entry points,
the frozen headers, the `frontend/` reader/lexer/parser/module-loader/analyzer
(LEX/SYN, IMPORT, names, types, conversions, layout, static instruction checks,
const_expr form, CFG/reachability/DI, missing returns, call ordering/safety,
safety contexts and annotations), the CT evaluator (const/static-var/const-local
values, demand order/cache, static initializer images), IR finalization
(`TcIR`/`TcUnit`/`TcBlock`/`TcInstr`, objects, consts, named arguments), the
deterministic IR text dump, the W-aware runtime semantic core (integer/float
arithmetic, conversions, exact deterministic scalar formatting, standard input
tokens) and the reference VM (regions, objects/sub-objects, pointer states, all
51 opcodes, calls/`D`, I/O, mandatory traps, commit semantics, checked-build
bounds/dangling/uninitialized detection).  The full W=64 AArch64 backend emits
deterministic assembly for all value types and opcodes, implements the AAPCS64
argument/return surface (composites, HFA, large by-reference composites and indirect returns, `fnptr`/
`call_indirect`), the object-table driven memory helpers (mandatory and
checked-build traps), reset entry/region layout/static `.data` and drives
clang/lld to an ELF or flat image with ICF disabled.  The reset entry clears
BSS before `tc_main`, and far conditional/switch/return transfers use a local
skip plus an unconditional transfer (RISC-V uses the auipc/jalr sequence).  The
freestanding runtime is a target-neutral core with platform seams: `aarch64-baremetal` uses PL011 UART0
for program stdout and framed stdin, PL011 UART1 for the exit record and PSCI
shutdown (no semihosting), while `arm32-baremetal` is an independent Cortex-M7
backend with the base AAPCS32/ILP32 softfp classifier, 32-bit word-size
semantics, int64 helpers and software binary64, qemu-system-arm execution and
a semihosting exit record; binary32 uses FPv5-D.  `riscv32-baremetal` is an
independent RV32IMAFDC/ILP32 soft-float backend with an NS16550A UART0
stdout/stdin seam, a semihosting exit record, the SiFive test finisher and
qemu-system-riscv32 virt execution; its runtime adds the RV32 compiler-runtime
64-bit divide/remainder helpers.  All four device policies, checked build, generated ABI fuzz,
implementation-limit/scale/far-branch regressions, ELF/symbol audits and 32/64
profile isolation are tested.  Frozen contract
ownership is indexed in [CONTRACTS.md](CONTRACTS.md).

## Reading guide

- Current implementation status and test counts are summarized near the end of this file.
- The directory tree below describes module ownership and target boundaries.
- Frozen contracts and private implementation conventions live in
  [CONTRACTS.md](CONTRACTS.md).
- Test entry points, labels and reproduction commands live in
  [tests/README.md](../tests/README.md).

The 0.0.47 toolchain implements split language/toolchain versions, three private
entry points, one implementation-error exit mapping, project initialization,
compiler path consumption and the project test runner. `tc --init-project`
generates the complete template in the canonical current directory with pre-write
identity checks and rollback. `project/manifest.c` provides the private
`tc.project` v1 parser and nearest-ancestor root-discovery APIs.
`project/paths.c` and `base/path.c` bind the canonical source, ordered
manifest/CLI include roots, manifest default profile and project-root-relative
display paths into `tc-vm` and `tc-aot`; diagnostics, IR metadata, VM traps and
AOT source strings consume those display paths. Module identity uses bound parent
directories and actual entry names, and root/import sources are parsed from their
bound descriptors with nonblocking bounded reads. `driver/test_runner.c` implements
one-level discovery/filtering, fd-anchored beneath resolution, strict sidecars,
private read-only snapshots, serial fork workers, timeouts, bounded stream
capture (at most 1 MiB of actual stdout, with full-stream comparison),
structured results, reports and exit mapping. P4a adds the shared deterministic
line map, private AOT `.file`/`.asciz`/`.loc` and source-comment emission, and a
minimal DWARF v4 CU with clang-generated `.debug_line`. T1 adds VM/AOT
`--dump-ir[=<path>]`, VM `--trace=ir,call,mem,io,trap` with text/jsonl encoding,
limits and output selection, VM/AOT `--stats` with output selection, structured trap
context, explicit output identity/reservation guards and deterministic observation
output; its evidence entry point is `t1.observe`. T2 exposes VM/AOT
`--dump-linemap[=<path>]` and public `tc-aot --debug`, reusing one final-IR
line map for JSON v3, synthetic VM addresses, `.loc`, source comments and the
DWARF v4 CU. Its evidence entry points are `t2.debug` and the real
qemu-gdbstub/gdb smoke `t2.gdb`. T3 adds the private VM GDB stub
(`vm/gdb.c`, `gdb_peer.c`, `gdb_rsp.c`, `gdb_journal.c`): `tc-vm --gdb` uses a Unix
socket in a private `0700` directory on Linux and macOS; `--gdb=0` remains accepted.
Linux authenticates peers with `SO_PEERCRED`; macOS uses `getpeereid`. Nonzero ports
are rejected.
`--gdb-stdout-journal=<dir>` is mandatory.
It exposes synthetic IR addresses and `target.xml`/memory map, supports
breakpoints/step/continue, monitor and extended restart, and provides an atomic
stdout journal plus resumable stdin. Writes are rejected by default;
`--gdb-allow-write` enables restricted writes. Evidence entry points are
`gdb_journal.unit`, `gdb_rsp.unit`, `vm.gdb.protocol` (451 checks),
`vm.gdb.semantics` and `vm.gdb.e2e`; none of these debugger tests are fast.
P4b adds `vm/debug_elf.c`, a private ELF/DWARF writer for
`tc-vm --gdb-elf-out=<path>`. It reuses the shared line map and synthetic addresses,
emits source function symbols and DWARF v4 lines without external tools, and covers
AArch64, ARM32 and RISC-V32 profiles. Its evidence entry point is
`toolchain.debug_elf`. T4 adds diagnostic JSONL. T5 adds CMake presets, fixed
CTest labels, the unified `tests/run.py` entry point and the authenticated
`tests/tools/tc_reduce.py` reducer. T6 verifies root-relative debug paths and
`DW_AT_comp_dir=.` together with repeatable, root-independent debug artifacts.
`driver/aot_workspace.c` owns private temporary-directory/file creation,
identity-checked cleanup and workspace lifetime; `driver/aot_driver.c` keeps tool
execution and artifact publication. The S1 determinism runner supports phase
selection, deterministic sharding and progress output, with
`determinism.s1_runner` covering that interface. CMake also writes a build-tree
`tc-toolchain.json`; `tests/toolchain.py` shares the selected tools between CTest
and direct scripts, `tests/run.py --exec` runs ad-hoc commands in that environment,
and `tests/acceptance.py` provides single-process or sharded scheduling, historical timing weights,
identity-bound resume and JSON/JUnit evidence. `tests/closeout.py` keeps 51 closing obligations while
reusing 48 identity-matching CTest records and running three independent audits in parallel;
`--phase static` and `--no-reuse-gates` retain focused and raw paths, and `--base <revision>` checks
the committed branch diff. `tests/tools/acceptance_bundle.py` packages and verifies candidate evidence,
`tests/tools/test_impact.py` selects conservative PR coverage with full-suite fallback, and
`tests/tools/acceptance_report.py` reports timing percentiles without changing semantic deadlines.
CI/ASan share signed candidate bundles with Release; nightly runs performance and long-scale suites.
Raw-asm object auditing covers source-attributed literal pools, exact mapping symbols and ELF
REL/RELA addends; raw-line, managed-label, range and raw-token lookups are indexed.
`tests/tools/performance_baseline.py`
records compilation, artifact size, VM/QEMU execution and child-process RSS
high-water marks without imposing timing or memory thresholds; its CTest entry is
`toolchain.performance_baseline`. Evidence validation and release-audit integration are available through
`tests/tools/g11_evidence.py`; current gate status is in
[docs/gates/README.md](../docs/gates/README.md).  The current suite has 158
registered CTests (78 fast); closeout runs 2 automation gates and 51 closing checks, with 48 CTest records reused and three independent audits parallelized. PRs use impact selection, push/tag candidates use the full Linux matrix plus macOS host smoke, and nightly runs performance/long-scale suites. G0–G14 PASS. Compiler and
observation output guards protect
stdio, project inputs, explicit outputs and reservations before publishing diagnostics
or artifacts.

The test harness reads process relationships through Linux procfs or cached macOS
libproc bindings, with a `ps` fallback, and supports bounded `--jobs` case workers.
Case and cleanup deadlines are independent; process/watcher joins are bounded and
cleanup failure fails closed. Determinism, size/layout, S9/S10 and ABI-fuzz scripts
expose ordered `--jobs` parallelism; `harness.selftest_stress` and
`adversarial.harness_timeout` cover high-load timing and process identity.
Mutation audits reuse private build trees and force targeted object/binary rebuilds,
then verify that the mutant artifact changed. `TC_TEST_METRICS=1` enables optional
observational timing/subprocess counters for size/layout tools; time and RSS remain
non-threshold measurements.

The 0.0.48 runtime modularization design is frozen and delivered: four-profile 4 KiB alignment,
section GC, explicit roots, runtime modules, type-specific helpers, `D+1` frames, dual arenas,
16 KiB tokens, real-allocator alignment and S11 artifact/determinism gates. G12 is PASS and 0.0.48
is released; see the [development test plan](../docs/plans/TC开发计划-0.0.48.md) and
[runtime modularization design](../docs/designs/TC运行时模块化设计-0.0.48.md).
`tests/tools/runtime_size_baseline.py` provides independent ELF/section/BSS and archive-closure
inspection, while `tests/tools/arena_capacity_check.py` builds the host-only dual-allocator prototype
under `.tmp/`.

The 0.0.49 [backend efficiency design](../docs/designs/TC后端执行效率设计-0.0.49.md) and
[development test plan](../docs/plans/TC开发计划-0.0.49.md) are frozen and delivered: four-profile
field/small-struct access, conservative frame analysis, call fast paths, native AArch64 F32/F64,
ARM32 F32 and RISC-V32 F/D arithmetic/comparison, and `tc-aot --opt-report[=<path>]`. ARM32 F64
remains software-implemented. Generated-code FP-state tests cover normal values, NaN/Inf fallback,
strict traps, return bits, caller state, helper hits and timeouts. G13 is PASS and 0.0.49 is released.
Backend-efficiency reports validate the frozen calibration, current toolchain and baseline binding;
review evidence uses the shared schema with JSON/JUnit/worktree/output-identity integrity checks;
product tools resolve from `TC_BUILD_DIR`; permission-negative tests drop to `nobody`; LEX fuzz uses
8×25 deterministic shards while preserving the original 200-trial sequence.

The 0.0.50 [language standard](../docs/standards/TC语言及编译器标准-0.0.50.md),
[inline assembly and runtime intrinsics design](../docs/designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md)
and [development test plan](../docs/plans/TC开发计划-0.0.50.md) are frozen. G14 passes and branch closeout
is complete; the standard is normative, the intrinsics registry uses only TC core types and helper calling
conventions are implementation details. The implementation includes private `TcParseAsm`/`TcInstrAux`/
`TcAsmOperand`/`TcIntrinsicId` interfaces, 53-opcode/87-diagnostic/10-entry registry tables, raw-line
linemap fields, raw-asm frontend and SEM, `TC_ASM` lowering, managed labels, deterministic printing,
three-backend allocation and clobber/base preservation, raw-line debug emission, source-mapped
relocatable-object audit, private external-symbol test injection, fail-closed assembler/linker handling,
core read/write/writeln/trap/platform-exit intrinsic lowering, four-profile VM/AOT parity, reserved-heap-ID
rejection and explicit top-level conditional exit. All product suites are real passing suites.

`tests/adversarial/` adds independent arithmetic/diagnostic/pointer oracles,
filesystem identity and output-publication attacks, ELF/fixture/archive failure
closure, link-layout/module/runtime-buffer failure closure and 44 layout mutants,
harness deadline/cleanup/process-identity checks, negative release-workflow and
review-evidence schema/JUnit-integrity mutations, and 29 critical source/evidence mutants
covering diagnostic ordering, signed overflow, NULL-trap handling, invalid-width rejection,
missing frame/object facts, NULL optimization-report profiles, the AArch64 composite
threshold, output identity, release auditing and three-backend
FP-state save/restore. The
release workflow requires SHA-pinned actions, read-only default permissions,
no `pull_request_target` or fail-open steps, commit-bound evidence queries and
identity-scoped candidate cleanup. `UBScan` is not a repository workflow;
UBSan is part of the `ASan` workflow.

```text
src/
  base/         assert version, canonical/display path context (shared foundations,
                no language semantics)
  contract/     frozen-contract check + zero-pass optimization policy
  diagnostic/   closed 87-code set, generated table, first-diagnostic selection
  frontend/     input arena num lex parse; module (discovery/IMPORT); sem (names/
                types/conversions/layout/instruction shape/const_expr form/CFG/DI/
                calls/safety/annotations); ct (compile-time values/cache/images);
                irgen (final IR materialization)
  ir/           type type_width instr block operand span region object address
                structs pointer_state print linemap (deterministic IR text dump
                and shared source line map)
  runtime/      alloc io trap profile module_loader (platform seams);
                semantics (W-aware integer/float/conversion core);
                semantics_float32 (binary32-only target module);
                format (exact §11.2 scalar rendering); input (§11.3 tokens)
  vm/           vm.h interp memory observe debug_elf gdb gdb_peer gdb_rsp gdb_journal
                (regions/objects/pointer state/all opcodes, deterministic
                tracing/statistics/trap context, private GDB stub/stdout journal)
  backend/      common (target-neutral freestanding core/memory/input/scalar/I/O modules, ABI data,
                toolchain mapping, emission statistics); aarch64 (emitter/AAPCS64 classifier,
                semihosting + PL011/PSCI platform instances, linker script);
                arm32 (independent Cortex-M7 emitter/AAPCS32 classifier, ARM
                EABI helpers, MPS2 platform, linker script); riscv32
                (independent RV32IMAFDC emitter/ILP32 classifier, compiler
                runtime helpers, QEMU virt platform, linker script)
  driver/       tc tc-vm tc-aot + shared CLI/profile selection, observation output,
                AOT driver, private AOT workspace lifecycle and project test runner
  project/      name validation, tc.project v1 parser/root discovery, compiler path
                binding/profile/include consumption, atomic init
```

`base/`, `contract/` and `diagnostic/` are shared **infrastructure**, not
language pipeline stages: their facts are consumed by every phase (and by the
runtime trap seam), so they must not be buried inside `frontend/`.  `frontend/`
owns the LEX/SYN/IMPORT/SEM/CT pipeline plus IR finalization: `input`
(arena/source/decode), `num` (exact decimal -> binary32/64), `lex`
(tokens/spans/LEX diagnostics), `parse` (EBNF + flat name-carrying parse IR),
`module` (discovery/IMPORT), `sem` (names/types/conversions/layout/instruction
shape, per-unit CFG/DI, call checks, safety contexts and annotation validation),
`ct` (CT values, demand order/cache, initializer images) and `irgen` (final flat
IR from parse IR + SEM + CT).  `ir/`, `runtime/`, `vm/`, `backend/` and
`driver/` follow design §14.

## Rules

- Source comments explain the code itself, cite the standard/design where
  useful, or state a self-contained fact.  Do not cite stage numbers, gate
  records, the test plan or audit findings in implementation comments;
  test-case ids belong to tests and the coverage matrix.
- Keep the target-independent core (`frontend`, `ir`, `runtime`, `vm`) separate
  from target-specific backends (`backend/<target>`). AArch64 is the 64-bit
  target; Cortex-M7 `arm32-baremetal` and RISC-V `riscv32-baremetal` are the
  two implemented 32-bit targets.
- The private build target `tc_core` contains the compiler, IR, runtime, and VM
  implementation. It is not installed and exposes no public API/ABI.
- Each source file has one module owner: `base/` + `contract/` are frozen
  infrastructure; `diagnostic/` owns the single diagnostic fact source;
  `ir/` owns representation; `runtime/` owns platform seams/profiles;
  `driver/` owns only CLI parsing and tool policy; `project/` owns project
  metadata/root discovery and initialization. Do not create a second
  table, profile instance or diagnostic code set in another directory.
- `tc`, `tc-vm` and `tc-aot` are the only tool entry points. `tc` does not compile
  or run user programs itself. Its `--init-project` operation creates missing project
  targets with pre-write identity checks and rollback; `--test` discovers and runs
  project tests with strict sidecars, private read-only snapshots, fork workers,
  timeout/bounded stream capture, structured results, reports and exit mapping.
  `--syntax-only`, `--sem-only` and `--static-only` are partial checks:
  exit 0 never claims a
  valid program.  A normal `tc-vm` invocation executes the finalized program on
  the reference VM.  A normal `tc-aot` invocation emits target assembly
  (AArch64, ARM32 or RISC-V 32);
  `--emit=asm|obj|elf|flat` assembles/links with the bundled freestanding target
  runtime.
  Capabilities outside the bound platform instance fail explicitly with exit 70
  and publish no wrong artifact. `tc_impl_error_exit` is the only private
  implementation-error mapping: OK→0, USAGE→2, IO/UNAVAILABLE/OOM→70,
  INTERNAL→71.
- Parse IR (`frontend/parse.h`) is intentionally not the frozen final IR:
  source names/type syntax stay until SEM, and field paths keep the
  `TcFieldRef` shape.  SEM resolves and validates them and owns the frozen type
  table; `frontend/irgen.c` materializes `TcInstr`/`TcIR` from the frozen facts
  and CT results.  Final-IR instruction arrays use arena-backed geometric growth
  (initial capacity 8). A private per-block capacity sidecar preserves the frozen
  `TcBlock` layout; `TcBlock.n` remains the logical count, and growth invalidates
  retained `TcInstr *`. Do not add source names to the frozen
  `TcOperand`/`TcInstr`.
- CT runs only after SEM is clean.  It owns `analysis->ct`; IR finalization owns
  `analysis->ir`.  After the type table freeze, only read-only type lookups are
  allowed (`tc_type_*_find`), never interning.
- Documented limits: 4 MiB source, 16 KiB token (source and runtime input), 64 MiB CT constant image, 256 type/block nesting
  levels, 8192 modules, 256 import depth and 4096 diagnostics. Layout, frame,
  temporary and argument-copy arithmetic is checked before VM access or artifact
  publication. Exceeding them returns `tc_error_internal` (exit 71); it is never a
  language diagnostic.
- Module loading is iterative with hash-indexed identities and geometric growth;
  duplicate member/field/label/local checks preserve source-order diagnostics without
  quadratic scans. `tc --test` caps each binary sidecar at 64 MiB, and GDB accepts only
  same-UID/GID peers on Linux and macOS private Unix sockets.
- Do not reintroduce a C host public library, embedding API, host ABI, or
  AOT embed mode.
- Both 32-bit and 64-bit targets are in scope. `usize`/`isize` are platform-word
  types; `sizeof`, `bitcast`, `trunc`, layout, and diagnostics must handle both.
  The VM executes the `aarch64-linux-user`, `aarch64-baremetal`,
  `arm32-baremetal`, `riscv32-baremetal` and `w32` profiles; the bare-metal
  profiles have both a reference VM profile and a native backend.
- The AArch64 backend consumes the same frozen `TcIR` as the VM and never
  re-parses the source or rewrites the type table.  It keeps object offsets
  identical to the VM for the in-region layout; absolute region bases are a
  platform/loader instance choice.  Values are allocated on the stack with a
  fixed temporary-register set (no regalloc); unsupported IR is rejected before
  any bytes are emitted.
- The runtime semantic core is shared with CT and all AOT targets: one
  implementation of strict integer/float rounding, exception priority and
  conversions.  `CT` maps a runtime trap kind to the corresponding
  `TC_CE_CONST_*` code; it does not keep a second arithmetic implementation.
  The exact 128-bit comparisons use `runtime/wide.c` so the core builds without
  `__int128` on the 32-bit target.
- Host code uses strict C11 and POSIX 2008. Feature-test macros are local to each
  translation unit; `realpath` users define `_XOPEN_SOURCE=700`, and Linux
  `_GNU_SOURCE` is limited to `getauxval(AT_EXECFN)`. Checked arithmetic, bit length,
  signed shifts, wide comparisons and temporary-file publication use portable
  C11/POSIX code. Compiler extensions are limited to format attributes and
  target-seam inline assembly; see
  [CONTRACTS.md](CONTRACTS.md#implementation-language-and-host-boundary).
- VM frame storage is host-backed but addressed in the profile's frame region.
  The built-in profiles reserve a frame region and `stack_size` for the default
  `D` (512/256/32/64).  AOT additionally enforces
  `frame_total*(D+1) <= stack_size` before emission, so a large frame may run on
  the VM but is rejected by AOT with the implementation error (exit 71) and no
  artifact; this is an implementation resource boundary, not a language
  diagnostic.  ARM32's 1 MiB code window rejects oversized functions at link
  time; a 30000-instruction far-branch regression is covered, but larger single
  functions depend on host/toolchain resources.
- `driver/aot_workspace.c` owns private AOT temporary-directory and file
  lifecycle, including identity-checked cleanup; `aot_driver.c` owns tool
  execution and artifact publication.
- Target backends share the freestanding runtime core, not target lowering:
  AArch64, ARM32 and RISC-V 32 keep separate emitters, ABI classifiers and
  startup/linker scripts.  Platform seam files own the console/termination policy; the core
  owns object checks, device-policy mapping and deterministic I/O.

Implementation starts from the 0.0.46 standard and design document; historical
code exists only in git tags.
