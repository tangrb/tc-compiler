# TC frozen contracts and toolchain governance

**Language status: frozen at 0.0.54. Toolchain version: 0.0.54.** This file is the
index for frozen language contracts and current private implementation conventions.
Language legality, diagnostics and observable behavior are governed by
[the 0.0.54 standard](../docs/standards/TC语言及编译器标准-0.0.54.md); architecture is
governed by [the design](../docs/designs/TC原生编译器设计说明书-0.0.46.md) and the
[0.0.50 inline assembly/runtime intrinsics design](../docs/designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md).

The 0.0.54 M0 contract is frozen. Version constants and the current 95-code
diagnostic tables are migrated; G17a module-path, G17b enum and G17c
conditional-compilation product behavior are implemented, while G17d
dynamic-memory product behavior is not implemented. The released
0.0.50 raw-asm/intrinsic interfaces, four-profile B0 baseline and product suites
remain implemented. Private intrinsic helper signatures and calling conventions
are implementation details, not a public ABI.

Shared infrastructure lives outside the four language layers so no phase owns it:
`base/` (assert/version), `contract/` (freeze check and zero-pass policy) and
`diagnostic/` (closed code set and first-diagnostic selection, also used by the
runtime trap seam).  `frontend/` owns the LEX/SYN/IMPORT/SEM pipeline.

## Ownership and freeze markers

| Contract | Header(s) | Owner | Frozen facts | Consumers |
| --- | --- | --- | --- | --- |
| Foundation | `base/assert.h`, `base/version.h` | contract/build | compile-time assertions; language 0.0.54, contract 3, toolchain 0.0.54 | all modules |
| Type identity | `ir/type.h` | IR + SEM | scalar singletons; interned `ptr`/`fnptr`/struct nodes; pointer equality; no W-dependent layout in a type; freeze after Analyze | SEM, CT, VM, AOT |
| Span | `ir/span.h` | LEX/SYN | file + 1-based line/column (Unicode scalar column); LEX valid-prefix bytes + 0-based invalid byte offset; `TC_SPAN_NO_INVALID_BYTE` | all diagnostics |
| Operands/args | `ir/operand.h` | SYN + SEM | VREG/FIELD/CONST/LABEL/FUNC/STRUCT/DISCARD; `_` is LHS-only; `TcArg.name == NULL` means positional; field names disappear after SEM | SEM, IR freeze, VM, AOT |
| Instruction | `ir/instr.h`, `ir/instr.c`, `ir/asm.h`, `ir/intrinsic.h` | SYN + SEM + IR | 53 internal opcodes; existing 51 source opcodes retain numeric order; `TC_ASM`/`TC_INTRINSIC` append; typed aux pointer; dynamic intrinsic result/terminator queries; IRgen emits active intrinsics for core I/O/platform operations | SEM, CT, VM, AOT |
| CFG/unit | `ir/block.h` | SEM | explicit successor/predecessor edges; one closed unit per function/program; vreg→type and vreg→object maps | SEM DI, VM, AOT |
| Struct/layout | `ir/structs.h` | SEM | field order/padding/readonly; per-profile `offset`/`size`; layout is never cached in `TcType` | SEM, CT, VM, AOT |
| Object/address | `ir/object.h`, `ir/address.h`, `ir/region.h` | SEM + runtime | five regions; object is the single boundary/lifetime/DI fact source; region+offset is not object identity; address 0 is reserved | VM, checked build, AOT |
| Pointer state | `ir/pointer_state.h`, `ir/pointer_state.c` | SEM + VM + AOT | §3.12 null/live/one-past/dangling permission matrix; one-past `ptradd`/`ptrsub` zero stays one-past; shared by addr/ptrdiff/memmove/bounds checks | SEM, VM, AOT |
| IR root | `ir/ir.h` | IR | `TcIR` binds exactly one profile; module metadata uses display paths while module ids retain loader identity; frozen type table; per-profile consts/objects/units | VM, AOT |
| CT results | `frontend/ct.h` | frontend/CT | typed CT value table (scalar bits / struct field tree), demand order and success/failure cache, target-declaration failure position, target-endian `TcInitImage` | IR finalization, L1/L3 tests |
| Runtime semantic core | `runtime/semantics.h`, `runtime/semantics.c`, `runtime/wide.h`, `runtime/wide.c`, `runtime/rt_memory.h` | runtime | W-aware strict/wrap integer arithmetic, division/shift boundaries, binary32/64 arithmetic with fixed exception priority and exact underflow, exact `mod`, `cast`/`trunc`/`bitcast`; failures are the 15 `TcErrorKind` values; freestanding-safe (no libc/math.h); exact 128-bit comparisons use `TcWide`, not `__int128`, so the same source builds for W=32 and W=64. VM and all target runtimes share one implementation of rounding and exception rules | CT (maps to `TC_CE_CONST_*`), VM, AOT |
| Deterministic scalar I/O | `runtime/format.h`, `runtime/input.h`, corresponding `.c`; `frontend/num.c`, `frontend/arena.c` | runtime | exact six-significant-digit `%g` rendering from the binary value, target integer/bool text, §11.3 complete-token parsing with EOF/short-read/error states; the same freestanding-safe formatter/parser/decimal converter serve the VM and all target runtimes | VM, AOT, tests |
| Reference VM | `vm/vm.h`, `vm/memory.c`, `vm/interp.c` | vm | five-region address space, runtime objects and field sub-objects, pointer states, frames/`D`, 51 base source opcodes plus private intrinsics; raw asm is AOT-only, mandatory traps, I/O commit semantics | `tc-vm`, tests, AOT reference |
| GDBstub | `vm/gdb.h`, `vm/gdb_internal.h`, `vm/gdb*.c`, `vm/gdb_peer.c`, `vm/gdb_rsp.c`, `vm/gdb_journal.c` | vm | private Unix-socket RSP, same-UID/GID peers, breakpoints/step/continue, monitor, extended restart, resumable stdin and mandatory stdout journal | `tc-vm --gdb`, `vm.gdb.*`, `t2.gdb` |
| IR finalization/print | `frontend/irgen.h`, `frontend/irgen_internal.h`, `frontend/irgen*.c`, `frontend/sem_internal.h`, `ir/print.h`, `ir/print.c` | frontend/IR | flat `TcInstr`/`TcUnit`/`TcIR` materialization from parse IR + SEM + CT; deterministic text dump | VM/AOT, L1 tests |
| Platform profile | `runtime/profile.h`, `runtime/profile.c` | runtime/driver | W∈{32,64}; five non-overlapping regions excluding address 0; `D≥1`; `disable_icf == 1`; stack/pointer alignment from `TcTargetDesc`; checked build only adds UB checks | VM, AOT, tests |
| Runtime seams | `runtime/io.h`, `runtime/alloc.h`, `runtime/trap.h`, `runtime/module_loader.h` | runtime | all-or-nothing sink; short-read/EOF/error source; allocator sizes are target-W; trap gets first error + line; device runtime resolves no imports | VM, AOT, freestanding |
| Diagnostics | `diagnostic/codes.h`, `diagnostic/diagnostic.h`, `diagnostic/diagnostic.c`, generated `diagnostic/table.c` | diagnostic (cross-cutting) | closed 95 codes (80 `TC_CE_*` + 15 `TC_RE_*`); conditional-compilation codes are emitted by the selector; stage and report stage; 1-based positions; first-diagnostic comparator; `TC_ERR_OUT_OF_MEMORY` separate | all phases, VM |
| Conditional compilation | `frontend/conditional.h`, `frontend/conditional.c`, `frontend/lex.*`, `frontend/parse.*`, `frontend/module.*`, `project/manifest.*`, `driver/cli.*`, `driver/frontend_driver.c`, `driver/aot_*.c`, `driver/test_runner_*.c` | frontend/driver/project | closed `E = B ∪ X`; 256 caller names, 16384 bytes per name, 64 group/expression depth; directive state machine and raw-asm opacity; byte mask preserves original spans; selected Token hash is deterministic; conditional imports only; AOT pre-scan/frontend hash drift maps to 71 | LEX/SYN, module discovery, VM/AOT, `tc --test`, `tc-reduce` |
| Zero pass | `contract/optimizer.h`, `contract/optimizer.c` | contract (frontend/backend consumers) | O0 and O2 run zero IR passes; `@fast`/`@fast_math` recorded only; `@inline`/`@noinline` stored only | VM, AOT |
| Build/CLI | `driver/cli.h`, `driver/cli.c`, `driver/tc.c`, `driver/profile_select.h`, `src/CMakeLists.txt` | build | private static `tc_core`; exactly `tc`/`tc-vm`/`tc-aot`; no install/public C ABI; one implementation-error exit mapping | tools, tests |
| AOT workspace | `driver/aot_workspace.h`, `driver/aot_workspace.c` | driver | private per-invocation workspace and temporary-file lifecycle; directory-fd-relative nofollow creation; identity-checked cleanup; no artifact publication | AOT driver, output/temp-file tests |
| AOT source-file table | `backend/common/source_files.h`, `source_files.c` | backend | dynamic ordered display-path table plus deterministic open-addressing hash; first-observation order is authoritative; NULL spans use `<source>`; checked growth maps capacity exhaustion to OOM; accessors fail closed on corrupt entries; emitter-owned idempotent cleanup | AArch64/ARM32/RISC-V32 emitters |
| Project model | `project/name.h`, `project/manifest.h`, `project/manifest.c`, `project/paths.h`, `project/paths.c`, `project/init.h`, `project/init.c` | project | private project-name validation; `tc.project` v1/v2 parsing/defaults/bounded reads; ordered source/include roots and shared root budget; v1 default `src` participates only for dotted imports; nearest-ancestor discovery; canonical/display path binding; init template, nofollow creation, identity preflight and rollback | `tc`, compiler drivers, project tests |
| Project test runner | `driver/test_runner.h`, `driver/test_runner_internal.h`, `driver/test_runner*.c` | driver/project | one-level discovery; fd-anchored beneath resolution; private read-only snapshots; ordered sidecars; serial fork workers; streaming capture, deadline and structured result frame; report/error precedence; import preflight uses each worker's own test-directory/include/source roots and stops at the first single-component match | `tc --test`, `project.test_runner` |
| AArch64 backend | `backend/aarch64/emit.h`, `emit_internal.h`, `emit*.c`, `start.S`, `link.ld`, `platform_semihost.c`, `platform_baremetal.c`; `backend/common/toolchain.h` | backend | W=64 full lowering and deterministic assembly; AAPCS64 composites/HFA/indirect returns; object-table memory helpers; frame/static layout, static `.data`, reset entry with BSS clearing and region facts; far conditional/switch transfers use a local skip plus `b`; semihosting and bare-metal platform instances; ICF disabled; platform-instance capability limits rejected before emission | `tc-aot`, L5/L6 tests |
| ARM32 backend | `backend/arm32/emit.h`, `emit_internal.h`, `emit*.c`, `rt_helpers.c`, `aeabi.c`, `aeabi_glue.S`, `platform_mps2.c`, `start.S`, `link.ld` | backend | Independent W=32 Cortex-M7 lowering; base AAPCS32/ILP32 softfp classifier (core-register pairs for int64/float64; composites marshalled as memory words with Rule C.4/C.5 split; >4-byte returns indirect); object-table helpers, frame/static layout, reset vector with BSS clearing, 1 MiB code window, ICF disabled | `tc-aot`, L5/L6 tests |
| RISC-V 32 backend | `backend/riscv32/emit.h`, `emit_internal.h`, `emit*.c`, `rt_helpers.c`, `compiler_rt.c`, `semi.S`, `platform_virt.c`, `start.S`, `link.ld` | backend | Independent RV32IMAFDC lowering; base ILP32 soft-float classifier (a0-a7, aligned 64-bit pairs, 2*XLEN by-value aggregates with the one-register split, >2*XLEN by reference, indirect returns); far `br`/`br_if`/`switch`/`return` use auipc/jalr; reset entry with BSS clearing; NS16550A UART0 stdout/stdin, semihosting exit record, SiFive test finisher; RV32 compiler-runtime 64-bit division helpers; ICF disabled | `tc-aot`, L5/L6 tests |
| Target runtime modules | `backend/common/runtime_core.c`, `runtime_memory.c`, `runtime_input.c`, `runtime_scalar.c`, `io_read_float.c`, `io_write_int.c`, `io_write_float.c`, `rt_alloc.c`, `rt_alloc_int.c`, `rt_alloc_float.c`, `runtime_internal.h`, `rt_abi.h`, `rt_platform.h` | runtime/backend | Freestanding core/memory/input/scalar/I/O modules with per-function/data sections; object-table memory checks (mandatory and checked), device-policy mapping, type-specific semantic and I/O helpers, arena allocator, 8192-byte static trap/exit record; platform seam supplies program stdout, exit-record channel and termination | AArch64/ARM32/RISC-V AOT, bare-metal tests |

`tc_contract_check()` in `contract/contract.c` is the startup/L0 aggregate
check. It must return `NULL`; any violation is an internal error, never a
language diagnostic. The toolchain version is not part of this frozen language
contract check.

## Toolchain governance

- `TC_LANGUAGE_VERSION` is `0.0.54`, `TC_CONTRACT_VERSION` is `3`, and
  `TC_TOOLCHAIN_VERSION` is `0.0.54`. Version output identifies both versions and
  the tool role; the three exact lines are asserted by the CLI and release tests.
- `tc_impl_error_exit()` in `driver/cli.c` is the only private implementation-error
  mapping: `TC_IMPL_OK`→0, `TC_IMPL_USAGE`→2, `TC_IMPL_IO`→70,
  `TC_IMPL_UNAVAILABLE`→70, `TC_IMPL_OOM`→70, `TC_IMPL_INTERNAL`→71. An unknown
  enum value fails closed as 71. Entry points and drivers must not add local
  non-usage→71 mappings.
- Source/import reads, diagnostic/output/temp-file writes, unavailable external
  tools or platform capabilities, and actual allocation failure are environment
  or capability failures (70). Contract violations and documented implementation
  limits remain internal failures (71). Implementation errors never enter the
   95-code language diagnostic table or diagnostic JSON.
- OOM prints exactly
  `<tool>: TC_ERR_OUT_OF_MEMORY: OutOfMemory: memory allocation failed`.
  Other implementation errors print `<tool>: <impl-error>: message[: detail]`.
- Frontend, VM and AOT allocation failures use this single external OOM class
  (`TC_IMPL_OOM`, exit 70). Backend `TC_*_EMIT_OOM` statuses and emitter OOM flags
  are private propagation details; the AOT driver must collapse them before
  reporting. If a later release exposes allocation subcategories, it must add
  them below this boundary without changing the frozen language diagnostic set
  or the current external name, message and exit status.
- `tc` is a project tool, not a compiler/run entry. Its operation must be first;
  help/version stand alone; operations and timeout cannot repeat; `--` terminates
  options only after a recognized operation. `--test-timeout=<seconds>` is
  test-only, nonempty ASCII decimal and uint64-bounded. `--init-project` and
  `--test` are implemented; neither operation invokes an external compiler,
  AOT toolchain or public embedding API.

### Implementation language and host boundary

- The compiler toolchain is implemented in strict ISO C11. CMake 3.16 or newer
  sets `CMAKE_C_STANDARD=11`, `CMAKE_C_STANDARD_REQUIRED=ON` and
  `CMAKE_C_EXTENSIONS=OFF`; each freestanding target runtime is compiled with
  `-std=c11`.
- The host tools require a POSIX 2008 environment. Feature-test macros are local
  to the translation units that need them: use `_POSIX_C_SOURCE=200809L` for
  POSIX interfaces (including `mkdtemp`), `_XOPEN_SOURCE=700` where `realpath`
  is used, `_DARWIN_C_SOURCE` for macOS interfaces, and `_GNU_SOURCE` on Linux
  only for the `getauxval(AT_EXECFN)` fallback and `SO_PEERCRED`. Linux `/proc`,
  macOS `F_GETPATH`/`_NSGetExecutablePath`, `/dev/fd`, macOS `st_gen`, `flock`,
  macOS `getpeereid`, and Linux `SO_PEERCRED` are platform-specific interfaces,
  not portable C or POSIX promises. `flock` is retained for the GDB journal
  because POSIX record locks are process-associated and do not provide the
  required open-file-description exclusion between descriptors in one process.
- AOT compilation creates a per-invocation `0700` workspace with `mkdtemp`.
  Assembly, object and image entries use fixed basenames and directory-fd-relative
  `openat` with `O_CREAT|O_EXCL|O_NOFOLLOW`; external tools receive file
  descriptors rather than temporary pathnames. Workspace creation records the
  parent directory fd, leaf name and directory identity. Cleanup rechecks that
  identity with `fstatat`, removes only the original directory with
  `unlinkat(AT_REMOVEDIR)`, and fails closed on replacement before publishing output;
  `--keep-temps` retains the workspace. GDB journal publication uses a no-replace
  `linkat` commit. `mkstemps`, `renameatx_np` and `MSG_NOSIGNAL` are not used; the
  GDB entry point ignores `SIGPIPE` before serving clients.
- The allowed compiler extensions are `__attribute__((format(printf, ...)))`,
  `__attribute__((section(...)))` for freestanding runtime data with frozen section
  names, and register-constrained inline assembly in the AArch64, ARM32 and RISC-V 32
  platform seams. Overflow checks, count-leading-zero operations, signed shifts
  and VM address arithmetic use portable C11 integer operations; signed
  bit-pattern conversions avoid out-of-range implementation-defined casts. Wide
  floating-point comparisons use `TcWide`. `_Noreturn` and `_Alignas` replace
  the corresponding compiler attributes.
- TC source syntax, semantics and diagnostics are defined by
  `docs/standards/TC语言及编译器标准-0.0.54.md`; the language and contract versions are
  0.0.54/3.

### Development feedback and measurement

- `tests/determinism/s1_determinism.py` keeps the complete unsharded run as the
  gate default. `--phase` and deterministic shards are local feedback aids;
  `determinism.s1_runner` tests the interface, and shard reports never replace
  the complete suite.
- `tests/tools/performance_baseline.py` is an observational tool. Exit status,
  stdout, normal TC exit records and artifact sizes are checked; elapsed time and
  child-process RSS high-water marks are not pass/fail thresholds. Reports must
  state the RSS unit/scope and must not be used as a language contract.
- `TC_FRONTEND_MEMORY_STATS` is a default-off host-only statistics build. It records
  arena block payload/peak, copy, vector and DI counters for the private frontend-memory
  probe and `TC_FRONTEND_MEMORY_STATS_OUT` exit snapshot. The same build records private
  `frontend_performance` lookup calls, hash probes, string comparisons, direct-map accesses,
  index insert/grow/rehash/zero-slot counts and per-index allocation/copy/peak counters for
  SEM, CT, IRGen and the three AOT emitters. Counters saturate closed and the snapshot marks
  saturation; formal fixtures must reject a saturated snapshot. It adds no product CLI option,
  no freestanding fields and no target-runtime dependency.
  The snapshot is written to a private same-directory temporary file and atomically
  renamed only after a complete write; source/import aliases are rejected before reading.
  The 0.0.52 PhaseSpec freezes allocation-count, struct-size and CI-memory limits;
  reports must match the frozen fixture/profile and the freeze commit must be an ancestor
  of the validated candidate. The preflight matrix covers 125 file/pipe/devnull/closed/TTY
   combinations. Linux CI, ASan and the Release gate build with statistics enabled;
   the Linux CI statistics build is Release. Linux core excludes `frontend.memory_time`
   and the G16c host-bound `frontend.performance_(scale|time|final|source_files)` tests
   because formal evidence requires the macOS B0 toolchain identity. ASan core also excludes
   `frontend.memory_reproducible` because it requires a non-sanitizer Release candidate.
   These checks remain in the single macOS build/host/G16/G16c-preparation job and
   non-sanitizer local builds. The macOS job records isolated `frontend.memory_time` and
   G16c host-only acceptance reports and generates the G16c B1–Bfc reports plus Stats-OFF
   companion build; Linux validates commit, worktree, toolchain, CMake cache and
   build-artifact identity against the unpacked macOS builds before merging both host
   report sets into the candidate bundle and G16a/G16b full-regression evidence and
   assembling and attesting the final evidence bundles.
   Core threshold CTests compare the frozen numeric thresholds across toolchains; formal
   evidence generation additionally requires the B0 toolchain identity and time bands.
  Formal evidence records the frozen iteration count, warmup count and hashes of the
  candidate and baseline observational reports.
  Allocation counts are arena block allocations from the underlying allocator; arena
  suballocations are reported separately.
   G16c name indexes use `tc_frontend_name_hash`, power-of-two capacity, a 75% load limit and
   first-insertion-wins duplicate handling. Indexes with a known cardinality reserve their final
   capacity before insertion; the deterministic growth fallback starts at 16 slots. Retained
   member capacity is derived from the transient unique-name count rather than the final member
   count, preserving first-member order, duplicate diagnostics and retained lookup identity.
    G16c local lookup uses private `SemLocalIndex` and `UnitBuild` local-name indexes plus a SEM
    `stmt_to_local` direct map. Parameters remain visible and declarations become visible only
    after their statement; the direct map stores the actual declaration slot. The frozen report
    schema has one local-index resource bucket, so SEM and IRGen local-index build counters share
    `sem_local`; no frozen IR shape changes.
    G16c member/function mapping uses private SEM member/field indexes, SEM/retained
    declaration-to-member maps, CT function/declaration/local result maps, IR function/static-object
    maps and SEM/IRGen label indexes. Direct maps store only authoritative indexes or IDs; CT result
    maps and copied local names live in the compilation arena so private CT queries remain valid
    after CT arena release. IMPORT conflict prechecks build a member-name index and a local-name
    index filtered to import names, preserving source-order diagnostics without rescanning every
    local for every import.
  G16c observational RSS is the child-process high-water mark reported by `getrusage`; it is
  repeatable only as an observation and never enters deterministic comparison or a hard threshold.
  G16c observational reports require a separate default-off Release companion build; the time
   CTest entry configures and builds `<build-dir>-time` with the candidate C compiler before sampling.
   G16c Bfc reports retain every deterministic/observational raw sample, per-category scale fits and
   paired B0/Bfc memory/time observations; log-log slope and wall time remain observational.
   G16c evidence bundles bind PhaseSpec/schema/fixture/script/toolchain/source/binary identities,
   the complete B0–Bfc measurement matrix, frozen thresholds, strict JUnit, all 16 formal mutations,
   51 closeout records, the streaming-lexer decision and an annotated rollback tag. Missing, duplicate,
   escaping, hash-drifted, skipped or non-passing evidence fails closed.
- Hosted arena blocks grow from 64 KiB through 1 MiB as cumulative payload grows;
  ConstructScratchArena uses a compact 4 KiB geometric policy for small builders and grows to
  1 MiB for large builders. Analysis-owned compilation/SEM/function/CT/IR-builder/frozen-IR arenas
  also use the compact policy so independent arenas do not add 64 KiB reservations to tiny programs.
  Host-only `tc_arena_mark()`/`tc_arena_release()` use a monotonically increasing generation cookie,
  LIFO mark stack and fail-closed validation; release preserves the older block chain and cumulative
  `total` semantics.
  `TC_TARGET_RUNTIME` retains the fixed 64 KiB block policy and frozen layout.
- Frontend tokens use stable 16 KiB chunks. Small construction vectors keep four inline items,
  spill to a nested ConstructScratchArena and freeze to exact retained arrays. Each body, field,
  argument, type-parameter, annotation and raw-asm-header builder releases its scratch immediately
  after freezing; the parser scratch stack is also unwound on every failure path. Parse statement,
  const-initializer, argument and member payloads are tagged unions with active-kind assertions.
- Retained identifiers are interned in the compilation string pool. Token arenas are released
  after parsing; raw asm text and line spans are copied to the parse arena before that release.
  Driver import preflight destroys its token arena after each logical line and reopens one input
  descriptor at a time, verifying its recorded identity before reading. Raw asm bodies
  are tracked across physical lines so import-looking raw text is not queued as a module.
- Vector telemetry roles are explicit parameters compiled out of default builds, including the
  zero-valued `parse_other` role; default and statistics builds share the same `TcChunkVec` layout and
  default builds contain no statistics fields.
- SEM DI retains bits only for reachable `var` reads, assignment/`read` targets, field-path bases
  and `addr` escapes. Parameters, constants and module statics do not consume DI bits. Linear CFGs
  use one source-order pass; general CFGs process 256-candidate blocks with one reusable in/out pool.
  Flow diagnostics carry a private `(module, unit, node, check-order)` total-order key and use
  ordered insertion without changing the frozen `TcDiagnostic` layout;
  target checks precede operand reads even when they reside in different candidate blocks;
  the 4097th diagnostic is `TC_IMPL_INTERNAL`, while allocation failure remains `TC_IMPL_OOM`.
- Analysis-owned host memory is partitioned into compilation, SEM scratch, per-function scratch,
  CT, IR-builder and frozen-IR arenas. SEM publishes stable retained members and a deterministic
  name index before releasing scratch; lookup APIs never depend on parse pointers. Function
  CFG/DI/flow storage is released when `check_body` returns.
- CT values and cached images belong to the CT arena. IR finalization deep-copies every retained
  array, string, operand field path, raw-asm auxiliary array and initializer image into the frozen
  IR arena before publishing `TcIR`; copied-byte telemetry accounts for every retained write and
  span-index growth. Builder and CT arenas are then destroyed. Parse arenas are
  released after SEM-only retained publication or after successful IR finalization. Stable CT
  result tables and value trees are retained in the compilation arena so existing private CT
  queries remain valid after analysis returns; later image materialization uses that arena.
- `tc_arena_contains()` is a private host-only ownership probe used by lifecycle tests. It does
  not change allocator behavior, target runtime layout or the frozen IR contract.
- `performance_baseline.py --fixtures` delegates to
  `tests/tools/runtime_size_baseline.py` for the fixed 0.0.48 corpus. It runs the
  15 cases on all four profiles by default, checks static/VM expectations, emits
  asm/obj/elf/flat, and proves repeated ELF bytes are identical. Optional native
  execution requires one explicit profile and its QEMU executable. `--jobs` runs
  independent profile/case work in bounded threads and preserves report order;
  runtime archive symbol graphs are cached per profile.
- `runtime_size_baseline.py` independently decodes little-endian ELF32/ELF64
  headers, sections and `PT_LOAD` entries, recording artifact/section SHA-256,
  sizes and alignment. Archive dependency closure starts from object undefined
  symbols and follows the transitive archive-member graph through `llvm-nm`; it
  is not a substitute for the actual linker map. Schema 1 reports use
  `kind: "B0"` for the baseline and `kind: "B1"` for aligned/GC reports;
  they are generated beneath `.tmp/` and are not final size or dependency gates.
- `tests/tools/arena_capacity_check.py` builds a host-only probe under `.tmp/`
  with separate integer and floating-point allocators. It instruments a generated
  copy of `frontend/num.c`, measures 16 KiB tokens, mixed reads and
  restart/replay on all four profiles, and compares current exact growth with the
  geometric-growth prototype. Product runtime sources are not modified. Only the
  geometric prototype must fit the frozen 64 KiB integer and 384 KiB floating
  capacities; time and RSS remain observational.
- `driver/aot_workspace.c` is the sole owner of AOT temporary workspace and
  temporary-file lifecycle. It does not publish artifacts; `driver/aot_*.c` retains
  tool execution, output reservation and publication policy.
- CMake writes a build-tree `tc-toolchain.json` from the selected clang, LLVM
  tools, linker, QEMU and debugger paths. `tests/toolchain.py` is the shared
  resolver for CTest and direct scripts. `toolchain.source_size` scans the
  working tree and rejects new C/H files above 2,500 lines or 120 KiB; 1,500
  lines or 80 KiB is a warning threshold.
  The shared resolver also covers product binaries beneath
  `TC_BUILD_DIR/src/driver`; it prepends tool directories to PATH without
  embedding build-machine paths in release artifacts. Manifest parsing rejects
  duplicate keys, non-finite values and non-integer schema versions; bare tool
  names never add the current directory to PATH. Invalid explicit overrides and
  missing configured product binaries fail closed instead of falling back to a
  different executable. `tests/run.py --exec` runs arbitrary commands in that
  environment. `tests/acceptance.py` uses the versioned duration model for shard
  weights, execution order and soft budgets, and binds the model digest into
  evidence identity. Aggregate parents own their fixture children, including
  transitive setup closure; fixture time is attributed to the consuming item.
   Acceptance records distinguish `duration_s`, `fixture_duration_s`,
   `effective_duration_s` and batch-wall-clock `shard_duration_s`; only the last
   represents phase wall time, and none is a semantic threshold.
  `tests/closeout.py` keeps 51 closing obligations, reuses 48
  identity-matching CTest records and runs three independent audits in parallel.
  Gates and closing checks publish per-item evidence so interrupted invocations
  resume without rerunning completed work. `tests/tools/test_impact.py` maps
  frontend/runtime/VM/IR/backend modules to focused suites, supports staged,
  unstaged and untracked worktree paths, and fails closed to the full suite for
  shared contracts, CMake, test infrastructure or workflows. `tc-aot` itself continues
  to resolve tools from PATH so relocated release
  bundles remain relocatable.
- Backend-efficiency stage reports validate the frozen calibration and record the
  current toolchain identity before measurement. B0 must be bound to the exact
  calibration digest and provenance. When tool versions, the measurement script,
  or measurement fixtures change, the stage rebuilds the frozen B0 source commit
  with the current toolchain and compares only same-environment metrics; mixed
  toolchain comparisons fail closed. Frozen iteration counts remain a lower bound:
  the environment B0 may increase per-workload iterations to preserve the dynamic
  instruction target and the 1% startup limit, records the adjusted counts, and
  uses the same counts for B0 and Bf. Stage and measurement script digests are
  bound to the report, which is written before final validation.
  `backend.perf.environment` prepares one shared baseline for the four profile
  fixture children; the `backend.perf` parent validates and aggregates them.
Reproducible frontend-memory checks inherit the candidate CMake generator and
compiler-launcher configuration so independent builds compare equivalent link
commands and artifact identities.
Compiler-cache launchers are recorded in `CMakeCache.txt` but excluded from the
semantic `tc-toolchain.json` manifest, so enabling ccache/sccache does not alter
frozen toolchain identity.
- Property cases may declare paired `shard_index`/`shard_count` values. The
  `lex_random` adapter preserves the unsharded random sequence across shards and
  reports global trial numbers in counterexamples.
- Adversarial review evidence binds repository, branch and commit to the current
  origin/worktree. JSON parsing rejects duplicate keys and non-finite values;
  the validator enforces RFC3339 date-time strings, exact commit/SHA lengths and
  result-count invariants. JUnit validation checks required counts, unique
  testcase names, one outcome per testcase and failure/error/skipped nodes against
  the summary attributes; SKIP, disabled, empty, nested, count-only and
  hidden-failure reports fail closed. Closeout and ASan/UBSan success entries
  require positive test counts, success cannot carry failures, and technical
  readiness requires a clean worktree with every local, remote and extra
  validation entry successful. Evidence collection rejects untracked files rather
  than hashing an incomplete worktree diff, and rejects output paths that alias
  the manifest, JUnit input, findings input or artifact inputs.
- Root permission-negative children launched through `tests/harness/privilege.py`
  demote to the `nobody` account when the effective UID is 0; a missing account is
  an error, not a skip. Fixtures make temporary ancestors, detached roots,
  relocated parents and owned trees traversable by the demoted child. Non-root
  execution is unchanged, and
  `toolchain.presets` runs the privilege selftest.
- `tests/harness/runner.py` uses Linux procfs or cached macOS libproc bindings for
  process-tree snapshots and retains a `ps` fallback. `--jobs` uses forked case
  workers while preserving per-case timeouts, isolated work directories,
  deterministic report ordering and descendant cleanup. Case execution and
  cleanup have separate monotonic deadlines; watcher/process joins are bounded,
  and cleanup failure overrides a passing result or adds context to an existing
  failure. Harness timing logic is tested with injected clocks/pollers, while
  real-process tests use readiness handshakes and process identity rather than
  fixed sleeps or wall-clock pass thresholds.
- Mutation audits run in private `.tmp/` copies, reuse one build tree, delete the
  affected object, `libtc_core.a` and target binary to force a targeted rebuild,
  and verify that the mutant binary or staged linker resource changed before
  applying the kill criterion. A stale artifact is a test failure, not a killed
  mutant.
- `TC_TEST_METRICS=1` enables observational elapsed-time and subprocess counters
  for size/layout tools. It does not alter exit status, reports used as evidence,
  or any timing/RSS threshold.
- `tests/adversarial/` contains independent, fail-closed checks. Arithmetic,
  input, diagnostic and pointer expectations use Python models or explicit
  standard tables rather than VM/AOT agreement. M0 tool adversaries construct
  malformed ELF/fixture/archive inputs and require clean rejection; M1 layout
  adversaries cover alignment, GC, roots, ICF, target flags and malformed link
  evidence. Source mutation runs in a private `.tmp/` copy and must kill every
  registered mutant. Release-workflow mutations must be rejected by the release
  audit. Timing and RSS remain observational unless a documented implementation
  limit is the subject of the test.

### Project model conventions (implemented)

- `project/` owns private project-name validation, `tc.project` v1/v2 parsing and
  nearest-ancestor discovery. Discovery canonicalizes the start directory and
  stops at the first existing `tc.project` entry; a manifest symlink supplies
  content but does not move the project root. With no manifest, the start
  directory is the root and no include root is added.
- `project/paths.c` binds the canonical root source, manifest include roots and
  caller-cwd-relative CLI source/include roots in that order, plus the manifest
  default profile. v2 manifests own ordered `source` roots with default `src`;
  v1 adds that root lazily only for dotted imports. Source and include roots share
  the 32-root pre-canonicalization budget. Missing roots remain empty candidates;
  non-directory/dangling/loop failures are usage errors, while source and host I/O
  failures map to 70. An existing regular source does not mask a bad manifest; a
  missing/non-regular source does.
- Dotted imports resolve only through bound source-root fds, with nofollow
  intermediate directories and first-match ordering. `std`/`std.*` resolve only
  through the executable-relative private read-only stdlib root. Module identity
  remains canonical parent plus final dirent; a module instance may have only one
  source-root-relative package path. IMPORT diagnostics anchor the final path
  component, while import-name conflicts anchor the first component.
- `base/path.c` owns canonical/display separation. Display paths are relative to
  the canonical project root, use `../` externally and deterministic
  `./<basename>#<n>` fallback names. Display text is valid UTF-8 without Unicode
  Cc/Cf/Zl/Zp. Diagnostics, IR metadata, VM traps and AOT source strings consume
  display paths; canonical strings stay internal.
- A module instance is keyed by its bound parent-directory identity and actual
  final entry name, not its canonical string or inode. Symlink aliases merge;
  distinct hardlink names and case-sensitive entries remain separate. Import
  search starts beside the importer, then follows the ordered include roots with
  canonicalized parent directories, directory-fd-anchored nofollow queries and
  opens. Known non-regular candidates are rejected before open; a bound candidate
  is parsed from the same descriptor; observed-then-missing candidates and
  identity changes retry once before I/O failure.
- Root and import source reads use `O_NONBLOCK`, require a regular file and cap
  input at 4 MiB plus one growth-detection byte. Type/size/growth changes map to
  71; host I/O and actual allocation failures map to 70.
- Manifest I/O is nonblocking and bounded at 4 MiB. Host I/O failures and actual
  OOM map to 70, malformed/field/path input maps to 2, and size/growth limit
  failures map to 71. A bad nearest manifest is an error, not a reason to search
  outward again.
- `tc.project` v2 accepts repeatable `condition = "NAME"` fields. The compiler
  CLI accepts repeatable `--condition=NAME`; `tc --test` accepts the same form
  after `--test`. Names use the ASCII `IDENT` shape, reject `_` and the `TC_`
  prefix, are at most 16384 bytes, and form an order-independent set of at most
  256 entries after deduplication. Invalid input is usage exit 2.
- The condition environment is computed once from the bound profile, execution
  mode, checked state and caller set. It never reads host environment, time,
  random values, cwd or optimization level. `TC_STATIC`/`TC_VM`/`TC_AOT` and
  `TC_CHECKED`/`TC_UNCHECKED` each have exactly one true member.
- Conditional selection runs before ordinary tokenization and import discovery.
  Inactive branches retain directive/condition syntax checks and whole-file
  encoding checks, but suppress ordinary tokens, imports and later diagnostics.
  Raw asm bodies are opaque to directive scanning. The selector preserves file
  identity and physical line/column spans and records a deterministic selected
  Token hash.
- AOT pre-scan and frontend selection use the same environment and selected
  Token hash. A missing input or hash mismatch fails closed with implementation
  exit 71. `tc --test` passes the same environment to pre-scan and workers, and
  `tc-reduce` forwards caller condition options to every candidate.
- Init canonicalizes cwd and never creates a child directory named after the
  project. Its fixed order is name validation, `tc.project` precheck, `tests`
  precheck, joint fd1/fd2/target identity checks, directory creation, six target
  file creations, then the report. Existing files and symlinks are skipped;
  existing non-directory/symlink `tests` entries are usage errors. Directory
  prefixes are not followed.
- Init compares `(st_dev, st_ino)` for stdout, stderr, all six targets and
  resolvable skipped referents before any mutation or cached diagnostic output.
  An alias is a usage error (2) and does not replace an already determined first
  error. A closed fd is not itself an alias; report-time I/O determines the result.
  Internal descriptors are relocated above fd2 so they cannot reuse closed stdio.
  If a target identity cannot be resolved, stderr is treated as unsafe and cached
  diagnostics are discarded without changing the original error class.
- A create/write/close failure rolls back the current transaction in reverse
  creation order, rechecking identity before unlink/rmdir. Replaced entries are
  preserved and reported as `cleanup failed: <path>`; stdout stays empty. The
  created/skipped report is post-commit: its I/O failure exits 70 without rolling
  back committed files.
### Compiler output and debug conventions

- `tc-vm` and `tc-aot` snapshot original fd0/fd1/fd2 identities before opening
  internal descriptors. Internal descriptors stay above fd2. Closed standard
  descriptors are not aliases; the eventual diagnostic/result/artifact write
  determines the I/O result (70).
- Confirmed stdin/stderr aliases and VM fd1/fd2 mixing are silent usage errors (2).
  Explicit output aliases and output type errors are usage errors (2); host
  open/create/reservation failures are 70. These checks precede cached source
  diagnostics. A failed reservation cleanup is 70 and overrides an otherwise
  returnable usage error.
- Output identity is `(st_dev, st_ino)`, including root/import/manifest inputs.
  Non-regular outputs are opened without blocking and the returned descriptor
  is checked. Missing outputs use `O_CREAT|O_EXCL|O_NOFOLLOW` reservations.
  Regular AOT results and stream observations are written to same-directory
  private staging files, flushed and synced, then atomically renamed only after
  both the reservation and requested pathname still have the original identity.
  Failure preserves an existing output and removes a newly reserved target and
  staging file. New reservations use `0666 & umask`; executable staging adds an
  execute bit only where the corresponding read bit survived the umask. Final
  output symlink chains allow missing referents, resolve relative targets and
  reject cycles before reservation. A replaced reservation
  is preserved and makes cleanup fail with 70. Observation outputs commit
  independently of the formal AOT result; a trap or external-tool failure does
  not revoke them. A result path naming the original stdout is duplicated and
  streamed without truncation, including when stdout is a regular file. A
  preflight error is printed only after its diagnostic descriptor is proven
  safe, otherwise the mapped implementation status is returned silently.
- When analysis fails before the graph can enumerate all loaded modules, a
  breadth-first scan follows actual `import <ident>` statements, not
  arbitrary `.tc` files. It preserves logical-line continuations, continues
  after per-line LEX errors, searches beside each canonical importer and then
  through ordered include roots, stops at the first existing candidate and
  deduplicates regular referents by inode. Failed roots and failed symlink
  imports retain their canonical paths for this scan.
- CLI argument errors are cached rather than printed during parsing. Parsing
  continues only to establish the source/include safety set; the first error is
  printed after stdio and potential-input identity checks. Help/version stdout
  uses the same guard. Partial checks reject explicit `--emit`/`--output`
  before frontend work.
- Raw-asm source ranges include explicit AArch64/ARM32 literal pools: the emitter
  places an unconditional skip branch and `.ltorg` before `raw_end`, so pool
  relocations remain source-attributed without falling through into data. The
  object audit reads both REL and RELA addends, binary-searches source ranges and
  preindexes raw symbol tokens. Mapping-symbol exemptions use exact target ABI
  names and reject raw definitions/references; `.L` token scanning remains blind
  as required, while mapping-token scanning ignores comments and quoted strings.
  Out-of-range relocations to
  non-compiler symbols fail closed with 71; compiler memory helpers are accepted
  only when the raw text does not reference them.
- Raw-line lookup uses the contiguous per-instruction line-map entries. Managed
  label duplicate/reference lookup and backend label replacement use hash
  indexes, preserving source-order diagnostics and deterministic symbol suffixes.
- `TC_ASM` validation rejects unknown effect flags, embedded NULs, duplicate
  output object IDs, duplicate managed-label names/suffixes and non-canonical
  `imm_value` encodings. IR dumps print the asm header once followed by numbered
  raw lines.
- Observation-output cleanup returns `TcImplError`; conversion to a process exit
  status happens only at the CLI boundary. Cleanup I/O therefore remains 70 and
  is never reinterpreted as an invalid internal status.
- The shared deterministic line map emits `tc-linemap` version 3 with stable key
  order and external markers for `../`, `./` and cross-volume fallback display
  paths. AOT debug assembly uses those final-IR spans in instruction order for
  source comments and `.loc`; source strings remain project-root display paths.
- Public `tc-aot --debug` emits `.file`, `.asciz`, `.loc`, source comments and a
  minimal DWARF v4 CU (`.debug_info`, `.debug_abbrev`, `.debug_str`); clang's
  `-gdwarf-4 -fdebug-compilation-dir=.` produces `.debug_line`. `DW_AT_comp_dir`
  is `.`, `DW_AT_name` is the root display path, and code bounds use fixed local
  labels. `.debug_str` uses relocations rather than hardcoded offsets. Every IR
  instruction consumes one shared line-map entry in final global IR order.
  `--flat` has no final debug sections, while retained assembly keeps `.loc`.
- VM/AOT `--dump-linemap[=<path>]` writes the same JSON v3 map; the default is
  stderr. AOT never emits `vm_addr`. VM appends `vm_addr` after `col`, using
  `TC_DEBUG_CODE_BASE + 4 * global_insn_index` (`0x544300000000` for W=64 and
  `0x54430000` for W=32). External entries append `external:true` after the
  preceding key. Overflow in this synthetic address is internal failure (71);
  writer and observer cleanup failures remain I/O (70). Syntax/semantic-only
  modes reject the switch; VM rejects `--debug` and AOT rejects debug with any
  partial check (2). Observation destinations share output identity/reservation
  guards and shared-stderr ordering.
- VM `--gdb-elf-out=<path>` uses the same final-IR line map and synthetic addresses.
  The private writer emits a little-endian `ET_REL` image with no program headers or
  executable sections: `.symtab`/`.strtab`, `.shstrtab`, `.debug_abbrev`,
  `.debug_info` and `.debug_line`. Function symbols are global `STT_FUNC`/`SHN_ABS`
  entries named from source; top-level and instruction-free functions have no
  function symbol, while top-level instruction rows remain in the line table. The
  complete image is built before the preflighted output is truncated. Unsupported
  target machines and allocation failures map to 70; invalid synthetic ranges and
  representability limits map to 71.
- VM `--gdb[=<port>]` uses a Unix domain socket in a private `0700` directory on
  Linux and macOS. Linux authenticates accepted peers with `SO_PEERCRED`; macOS
  uses `getpeereid`. Only `--gdb` or `--gdb=0` is accepted; nonzero ports are a
  usage error. Accepted peers must have the same effective UID and GID as the
  stub process; other local users are rejected before RSP processing. The
  private `vm/gdb_peer.c` decision rejects invalid `uid=-1`/`gid=-1` values and
  every credential-system-call failure. Hosts that cannot provide a credible
  peer credential fail closed and cannot serve GDB clients.
  `--gdb-stdout-journal=<dir>` is mandatory. The private listener runs before each
  instruction and mirrors program stdout to an atomic journal while keeping
  resumable stdin available to the debugger.
- The GDB view uses the shared synthetic IR addresses and profile register width;
  `target.xml` and the memory map describe only that private view. Memory writes
  are rejected by default; `--gdb-allow-write` enables only restricted writes.
  `qSupported` accepts a negotiated feature suffix, and `qXfer` accepts the GDB
  comma-separated `offset,length` form as well as the original colon form.
- Local GDB 18.1 narrows a 32-bit architecture `code_ptr` register to 4 bytes even
  when `target.xml` declares 64 bits. GDB maps the predefined `code_ptr` type to
  the architecture's builtin function-pointer type; the register `bitsize`
  controls the RSP byte layout, not that type's width. The synthetic `tc_ir_pc`
  therefore uses `uint64` on every profile, retaining its 64-bit width, register
  numbers and 100/164-byte 32-bit `g` packets; architectural `pc` remains 32-bit
  `code_ptr` on ARM32/RISC-V32. ELF/DWARF semantics and RSP register layouts are
  independently tested. Real-GDB tests mark the synthetic range writable in the
  client so GDB selects `Z0`; the stub accepts kind=4 and the kind=2 sent by ARM
  Thumb and RISC-V compressed-instruction clients, but maps both to 4-byte IR
  boundaries without code-memory writes. ARM clients force Thumb mode when
  loading the debug ELF. GDB 18.1's ARM `stepi` requires an unavailable `sp`,
  so the ARM real-GDB test sends the RSP `s` packet and flushes GDB's register
  cache instead of fabricating architectural registers.
- GDB execution is passive with respect to program stdout, trap and exit parity.
  Extended restart (`RXX`) preserves committed I/O and unconsumed input but resets
  execution state.
- G11 evidence uses schema version 1 and records the full source commit, pinned
  container digest, raw GDB banner, four profiles, suite/case names and positive
  per-case assertion counts. Verification rejects SKIP, transcript/result mismatch,
  artifact digest mismatch, and provenance whose source commit differs from the
  evidence. Both `result.json` and `transcript.log` must be attested by the fixed
  `.github/workflows/gdb-evidence.yml` signer workflow; ordinary release audits do not require
  the artifact unless `--require-g11-evidence` is supplied.
- The release workflow validates a `v*` tag and its full commit SHA, then exports
  that pair as gate outputs. Build and publish must consume those outputs rather
  than recomputing the ref. Manual dispatch must select a tag; automatic and
  manual releases both require nonempty `result.json` and `transcript.log` from
  the fixed signer workflow. Evidence downloads use an isolated candidate
  directory, refuse to replace an existing evidence directory, and the release
  audit must run exactly once with `--require-g11-evidence`.
- Release workflow actions must be pinned to full 40-character commit SHAs.
  `pull_request_target` and `continue-on-error` are forbidden; the workflow
  defaults to `contents: read`, with write permission limited to the publish job.
  Evidence run queries must bind the audited commit, manual-dispatch event and
  successful status. Candidate cleanup is limited to the `mktemp` directory.
  `adversarial.release_workflow` and `release.s10_audit` enforce these controls.
- G16 passing evidence requires an annotated rollback tag whose resolved commit
  equals the evidence commit exactly. Ancestor-only acceptance is insufficient;
  an existing immutable tag that points to an older commit must not be moved or
  reused as proof for a later candidate. Corrective subgate tags use
  `gate-vX.Y.Z-g<gate>-corrective-<N>` with a positive decimal `N` without leading
  zeros; the active tag is recorded in `PhaseSpec.gates[].tag` and consumed by the
  evidence schema, generator, validator and release audit.
- CI and ASan push runs produce signed candidate/ASan acceptance bundles. Release
  verifies the same commit, workflow, event, ref, content identity, evidence hashes
  and attestations before rerunning long-branch, branch-diff and release-audit
  checks. Bundle verification requires the audited build directory
  and compares each phase's records with the complete CTest, gate or closeout item
  set. Missing, corrupted, incomplete or mismatched bundles fail closed.
   G16a/G16b evidence bundle v2 additionally treats stress measurements, both retained
   reproducible-build reports, the focused ASan/UBSan log/JUnit and isolated
   long-branch log/JUnit as typed evidence. G16c evidence binds the complete B0–Bfc report
   matrix, host acceptance, formal mutations, closeout and focused ASan/UBSan evidence.
   Release validation recomputes their identities and
  semantic checks; closeout logs must be nonempty and any closeout JUnit must be
  strict passing JUnit. The configured C compiler resolved by CMake must match
  the compiler recorded in the toolchain manifest, and reproducible probe builds
  use the same compiler configuration as the candidate.
  Performance, long-term and extended fuzz suites run in the independent nightly
  workflow and do not replace release gates.
- Automatic Release is triggered by `workflow_run` and reads the workflow file
  from the default branch. The final candidate commit and Release workflow must
  therefore be fast-forwarded to `master` before the release tag is pushed.
- Every Release step that calls `toolchain.install()` must bind
  `TC_BUILD_DIR` and `TC_TOOLCHAIN_JSON` to the configured build tree. The
  signed-evidence signer ref must match the release branch. The authoritative
  procedure is `docs/process/TC发布流程.md`.
- VM observation output is deterministic and stays on stderr or an explicit
  path, never program stdout. Shared-stderr order is diagnostics, IR dump,
  line map, trace/footer, trap, then stats. VM region peaks measure logical
  byte high-water marks: frame allocations, static objects, successful device
  accesses and code mapping slots (including the reserved first slot); the core
  creates no heap objects.
- AOT `code_bytes` is the pre-emission text-section demand, not linked object
  size. Fixed-four-byte targets count each emitted instruction as four bytes;
  RISC-V counts `call`/`tail` as eight and other instructions as four. Padding
  counts only inside `.text`; data/debug alignment does not. Thumb and RISC-V C
  compression can make the final `.text` smaller. With target statistics off,
  emitters bypass counter formatting and pending-line allocation.
- Builds and all generated test fixtures, temporary files and artifacts belong
  under project-local `.tmp/`; CTest exports `TMPDIR=${PROJECT_SOURCE_DIR}/.tmp`.
  The test runner prefers `TMPDIR`, with `/tmp` only as the product fallback when
  no environment setting is provided. Version-controlled test sources remain
  under `tests/`; neither `build/` nor `.tmp/` is committed.
- `tc --test` discovers only `tests/*/main.tc`, validates every filter and entry
  name before execution, and sorts selected tests by name bytes. An empty test
  set is valid, reports `0 tests`, and skips sorting when fewer than two names
  are selected. Discovery, test-directory, main and sidecar resolution stay anchored
  to bound directory fds; absolute or intermediate beneath escapes are usage errors.
  A missing tests root is a valid empty test set. An existing tests root that is
  not a real directory, including symlink, regular file, FIFO or socket, is a
  usage error. Named non-directory, non-symlink entries are usage errors before
  resolution. A tests root replaced between inspection and open fails closed as
  host I/O.
  Main and sidecar fingerprints are rechecked before use, then copied to unlinked private
  snapshots with a separate read-only descriptor. Linux binds the reader through
  `/proc/self/fd`; platforms whose fd-link open preserves the writer access mode
  bind it before unlinking the private path. Recursive imports are not snapshotted.
- Sidecars are validated strictly as `stdout.bin`, `stdin.bin`, `trap`, `exit`.
  Main input is capped at 4 MiB (71); `stdout.bin` and `stdin.bin` are each
  capped at 64 MiB before private snapshot creation (2); text sidecars are
  capped at 4 KiB (2). Worker stdin is always a private snapshot or immediate
  EOF. stdout is compared exactly and streamed to a private capture that
  retains at most 1 MiB (differences beyond it report the retained window as
  unavailable); stderr keeps its first 64 KiB plus total size.
  Timeout starts at the worker boundary, uses a saturated monotonic deadline,
  kills only an unreaped worker, discards stdout and retains stderr.
- Original fd0/fd1/fd2 identities are recorded before internal descriptors are
  opened. Import candidates for the joint output-alias preflight are collected
  with LEX per logical line; continuations preserve token boundaries and a LEX
  error does not suppress later logical lines. Candidate identities are recorded
  before type/size filtering. fd2 sharing fd0 or a project input is a silent usage
  error; a closed standard descriptor is an environment failure and is never
  reused internally.
- Each test runs in a fresh private `fork()` worker with fresh frontend/IR/CT/VM
  state. The worker changes to the bound project root, closes all non-whitelisted
  descriptors and never execs `tc-vm`. An inherited ignored `SIGCHLD` disposition
  stays displaced until the parent reaps the worker. Its fixed 24-byte result
  frame contains
  six native 32-bit fields in order `magic=0x54435452`, `version=1`, `status`,
  `impl`, `trap`, `exit_status`; statuses are 0 normal, 1 compile diagnostic, 2
  implementation failure and 3 root-mode anomaly. The parent requires the exact
  frame with no trailing byte and validates all field combinations. Corruption,
  worker anomaly or snapshot change is 71; environment/OOM/fork failure is 70.
- Test failure precedence is compile diagnostic, timeout, trap mismatch, exit
  mismatch, then stdout mismatch. Reports contain no PID, temporary path or
  elapsed time. A timeout reason preserves the original ASCII seconds argument.
- Current performance/cleanup boundaries: every report line revalidates all
  sidecar identities so a replacement stops output immediately; this is O(N^2)
  for N tests and intentional. A SIGTERM/SIGINT delivered before publication can
  leave a newly reserved zero-byte output because reservation cleanup is not
  signal-driven.

首诊比较键序：一般位置为 `origin`（标准 §12.2 #9，操作数内部优先）→
`same_site_rank`（#4，同 origin 类内专用码）→ `clause_rank`（#5）；在
`CALL`/`MAKE` 位置先应用 §12.2 #10 的 `same_site_rank`（调用安全 →
重复 → 未知 → 缺失 → 数量/多余 → 顺序 → 类型），再应用 origin。设计 §6 的
编号列表是规则索引，不是扁平字典序键链；#6/#7/#8 是布局/遍历/档案约束。
`CALL`/`MAKE` 的 `site_id` 把 #10 限制在同一调用的候选集合内；跨位置的同一 site 仍先按参数/字段检查顺序。L0 钉扎见 `tests/unit/README.md` 的 `TC-L0-DIAG-0001`…`0009`。

`tc_instr_lhs_is_valid()` 遵循 §6.15.1：任何有结果指令都可以用 `_` 丢弃结果，
无结果指令必须用 `_`。类型表在创建时预创建全部标量单例，`freeze` 后不再新增
任何类型节点（L0 `TC-L0-IR-0001`/`TC-L0-TYPE-0001`）。

## Closed-set rules

- The diagnostic table is generated from `tests/traceability/codes.json`; the
  JSON is generated from standard §13.3/§13.5.1 and the test plan's appendix A.
  Neither count nor spelling may be changed by an implementation change.
- `TC_ERR_OUT_OF_MEMORY` is not in `TcDiagCode`; it has a separate channel with
  the fixed print name `OutOfMemory` and message `memory allocation failed`.
- No warnings and no codes outside the 95-code set. Resource limits are never a
  substitute for a language diagnostic.
- 32-bit and 64-bit profiles are separate instances. Static results, layouts,
  consts, objects and golden values are never compared across W.

## Target and platform instances (implemented)

- **AArch64 64-bit**: `aarch64-linux-user` (semihosting stdout, loader-image
  stdin, PL011 exit record, semihosting exit) and `aarch64-baremetal` (PL011
  UART0 stdout and framed stdin, PL011 UART1 exit record, PSCI
  `SYSTEM_OFF`, no semihosting call).  The bare-metal linker script fixes code
  at `0x40000000`, the unused input-image symbol at `0x41000000` and the stack
  top at `0x4f000000`; the device region is `0x09000000` (both PL011s).  The
  UART stdin frame is `TCINTCIN`, an eight-byte little-endian length and the
  payload; the duplicate magic tolerates a console backend that consumes one
  leading byte.
- **ARM32 32-bit**: the selected target is `arm32-baremetal` (QEMU MPS2 AN500,
  Cortex-M7).  clang triple `thumbv7em-none-eabihf`, `-mfloat-abi=softfp
  -mfpu=fpv5-d16`.  The C/ABI convention is the base AAPCS32/ILP32 variant:
  arguments in r0-r3 then the stack; `int64`/`uint64`/`float64` in aligned
  core-register pairs; composites marshalled as 32-bit memory words (Rule
  C.4/C.5 split) with 4-byte alignment because TC layout is compact; signed
  narrow arguments are sign-extended to a full word, unsigned ones are
  zero-extended; returns in r0/r0:r1, and composites larger than four bytes
  through a hidden r0 pointer.  The VFP register classes of the VFP variant
  are not used.  Binary32 uses FPv5-D with roundTiesToEven and no FMA
  contraction; binary64 is implemented by the shared semantic core in integer
  arithmetic and contains no double-register FPU instruction, so the soft-float
  requirement does not depend on the target FPU.  The semantic core still owns
  overflow/underflow classification.
  Integer `add` with a zero constant is a non-trapping identity and is lowered
  by loading and storing the other operand without a scalar-helper call; all
  other integer operations continue to use the shared semantic core.
  Code starts above the M-profile vector page (`0x00001000`), the static
  region at `0x00100000`, the stack at `0x00300000`-`0x00400000` (`D=32`) and
  the injected stdin image at `0x20000000`; CMSDK UART0 at `0x40004000` is the
  exit-record channel and semihosting is the program stdout/termination
  service.
- **RISC-V 32-bit**: `riscv32-baremetal` (QEMU virt).  clang triple
  `riscv32-unknown-elf`, `-march=rv32imafdc -mabi=ilp32` (hardware F/D
  arithmetic, soft-float base-integer calling convention).  Arguments use
  a0-a7: 32-bit scalars in one register, `int64`/`uint64`/`float64` in a
  register pair (or one register plus one stack word when only one remains),
  composites of at most 2*XLEN bytes by value in words (whole composite on the
  stack when two words do not fit, with the one-register end-of-list split),
  and larger composites by reference to a caller copy.  Stack alignment is 16
  bytes; returns use a0/a1 and composites larger than eight bytes use a hidden
  a0 pointer.  TC structs are byte-packed, so by-value aggregates have a
  four-byte stack slot.  Signed narrow arguments are sign-extended; bool is
  0x00/0x01.  Code starts at `0x80000000`, the static region at `0x81000000`,
  the stack at `0x87800000`-`0x88000000` (`D=64`) and the device window at
  `0x10000000` (NS16550A UART0 and SiFive test finisher).  Program stdout and
  framed stdin use UART0 (`TCINTCIN`, length and payload); the exit record
  uses semihosting SYS_WRITE0 on stderr and termination uses the test finisher.
  The runtime provides `__udivdi3`/`__umoddi3`/`__divdi3`/`__moddi3` because
  RV32 has no 64-bit division instruction.  startup sets `mstatus.FS` before
  any F/D instruction.  Generated float units keep the saved `mstatus` in a
   register separate from the `fcsr` value, save it before writing `fcsr`, and
   restore `fcsr` before restoring `mstatus`, because an `fcsr` write marks
   `mstatus.FS` dirty.
- **Device policy**: the target runtime applies all four `TcDevicePolicy`
  values with the VM's mapping (`REJECT`/`READ`/`READWRITE`/`VOLATILE`, the
  last only for `load.volatile`/`store.volatile`).  Device accesses use one
  target-sized transaction, not a byte-wise copy.  `--device=<policy>`
  overrides the selected profile's device region policy for a test/platform
  instance; it is not a language-level option.
- **Device-side imports**: AOT resolves imports at compile time only.  The
  freestanding runtime has no module loader and no host file access; stdin is a
  loader-injected length-plus-bytes image.
- **Runtime arenas**: a 64 KiB integer arena serves input token/replay/scratch
  buffers and a separate 384 KiB float arena serves exact decimal conversion.
  `runtime/rt_config.h` is the shared source of profile `D`, `D+1` frame
  capacity and arena sizes. The ARM32 profile uses 64-bit
  and 32-bit helpers from `aeabi.c`/`aeabi_glue.S`; the RISC-V profile uses
  `compiler_rt.c` for 64-bit division/remainder.  No libc or host compiler-rt
  archive is linked.  Checked build is available on all targets and only adds
  UB checks.
- **Artifacts**: `tc-aot --emit=asm|obj|elf|flat` binds one target/profile per build;
  the ELF is static, has no interpreter/dynamic section/undefined symbols, and
  ICF is disabled. Default runtime archives and linker scripts resolve relative
  to the real executable. Before output reservation they are canonicalized for
  alias protection; selected resources are opened nonblocking, verified as
  regular files, retained by descriptor and passed to clang/lld as `/dev/fd/<n>`
  data arguments. Temporary assembly, object and image files are created in the
  per-invocation private workspace and retain their original descriptors.
  Child stderr is bounded, drained before wait, and redacted only for
  private temporary paths before diagnostics are forwarded. Toolchain or
  platform-instance failures exit 70 without publishing an artifact.

## Front end (implemented; not a frozen cross-module contract)

The LEX/SYN pipeline lives under `src/frontend/`:

| Area | Files | Facts |
| --- | --- | --- |
| Input/arena/limits | `frontend/input.h`, `input.c` | source read is an API error on failure; documented limits (4 MiB source, 16 KiB token for source and runtime input
(identifier/annotation/float), 64 MiB CT constant image, 256 nesting, 8192 modules,
256 import depth, 4096 diagnostics) are implementation errors, never language codes;
layout/frame/argument-copy arithmetic is checked and overflow is an implementation
error before VM access or artifact publication; arena-owned parse lifetime |
| Exact literals | `frontend/num.h`, `num.c` | decimal -> binary32/64 with roundTiesToEven using integer arithmetic only; reports rounded-to-zero / rounded-to-infinity for `TC_CE_LITERAL_LEX_RANGE` |
| LEX | `frontend/lex.h`, `lex.c` | UTF-8 decode, BOM/U+0000/non-ASCII rejection, `///` comments, `\` continuation, longest-match tokens, mnemonics/suffixes, annotations, DISCARD, INT/FLOAT values, token spans |
| SYN | `frontend/parse.h`, `parse.c` | EBNF §14; flat one-op-per-line parse IR; source names and type syntax retained for SEM; `TcFieldRef`-shaped paths; named args; `switch` targets; spans and end positions; all six SYN-specific codes plus `TC_CE_SYNTAX` |

The parse IR is **front-end internal** (`TcParseModule`/`TcParseStmt`/
`TcParseInstr`/`TcParseType`/`TcParseValue`).  It deliberately does not force
the frozen final `TcInstr`/`TcIR`: opcode shape/type/security checks, name
resolution and struct identity are semantic facts.  SEM resolves the parse IR
and freezes the type table; materializing `TcInstr`/`TcIR` belongs to IR
finalization.  No source names may be added to `TcOperand`/`TcInstr`.

The tool-visible partial checks are `--syntax-only` (LEX/SYN of the root
source only; imports are not loaded), `--sem-only` (LEX/SYN/IMPORT/SEM) and
`--static-only` (all static stages through CT and IR finalization); exit 0 for
any of them is a partial check, not a valid-program claim.  A normal `tc-vm` invocation executes the reference VM;
a normal `tc-aot` invocation emits target assembly (AArch64, ARM32 or RISC-V32), or
exits 70 without publishing an artifact when the platform instance is outside
the implemented capability.  The driver prints one stable line per
diagnostic:

```text
<file>:<line>:<column>: error[<LEX|SYN|IMPORT|SEM|CT>]: <TC_CE_*>: <print-name>
```

## Static pipeline (implemented; not a frozen cross-module contract)

| Area | Files | Facts |
| --- | --- | --- |
| Module discovery | `frontend/module.h`, `module.c` | root must be `#program`; iterative depth-first import traversal in source order; single-component imports search the importer directory then include roots, dotted imports search only ordered bound source roots, and `std` uses the private root; bound parent-directory identity plus actual final entry name is the instance key; observed candidates fail closed without fallback; v1 implicit `src` activates only for dotted imports; identity hash table and geometric module/frame growth; `module_order` fixed before IMPORT/SEM; `#program` import target is parsed but not recursed; 8192-module and 256-depth budgets are implementation errors |
| IMPORT | `frontend/module.c`, `frontend/sem*.c` | the five `TC_CE_IMPORT_*` codes report in the IMPORT stage; duplicate/circular priority; import names occupy the module namespace; shared/longest dotted prefixes resolve deterministically; imported private access; diamond reuse keeps one instance and one static-storage copy |
| Names/members | `frontend/sem.h`, `frontend/sem*.c` | value/type/label namespaces; module `Self`/`m`; bare value member is `FUNCTION_SCOPE_ACCESS`; struct name in value position is `TYPE_MISMATCH`; duplicate member/parameter/local diagnostics use hash indexes while preserving source-order related positions; public/private and `PRIVATE_TYPE` positions |
| Types/literals | `frontend/sem*.c` | one interned type table per Analyze, scalar singletons, `ptr`/`fnptr` interning, nominal structs; `isize`/`usize` independent of fixed-width types; literal category/suffix/sign/range per W |
| Conversions | `frontend/sem*.c` | category matrix before width for `bitcast`; `trunc` only narrows; `cast` is numeric/bool only; W-dependent widths |
| Layout/`sizeof` facts | `frontend/sem*.c`, `ir/structs.h` | fields are compact, `@padding(N)` adds N bytes, no implicit alignment or tail padding; sum overflow in W-bit `usize` is SEM `LAYOUT_OVERFLOW`; types never cache layout |
| Instruction shape | `frontend/sem*.c` | opcode arity/operand category checks, mode matrix, no-result LHS rule, field/make and call argument type checks, `sizeof` type argument |
| const_expr form | `frontend/sem*.c` | `const`/`static var` initializers use the §3.10 positive op set and only const value references; unlisted ops, mode/volatile suffixes, pointer/`fnptr` bitcasts, and var/parameter/static-var references are SEM `CONST_FORM`; `@padding(N)` N form is the separate `CONST_FORM` check |
| CFG/DI | `frontend/sem*.c` | one closed unit per program/function; instruction/declaration nodes, labels as block entries, all `br`/`br_if`/`switch` edges, `return`/`trap` terminal, call atomic, reachable end; `U[n]` initialization and the maximum fixed point of standard §5.7.1; unreachable code excluded from DI and return propagation |
| Returns | `frontend/sem*.c` | `return` only in functions; void/non-void forms; operand type; non-void reachable end and empty body report `MISSING_RETURN` at the return type with the `end` related position; void/program natural end, trap and non-exiting loops are legal |
| Calls | `frontend/sem*.c` | signature collection first; direct/indirect; target visibility, call safety, result shape, arguments (duplicate → unknown → missing → count → order → type), receiver; recursion allowed; `call_indirect` positional only |
| Safety | `frontend/sem*.c` | lexical unsafe context (`@unsafe`/`@fast`/`unsafe` block); load/store/memmove/ptradd/ptrsub/call_indirect and ptr↔int/fnptr↔int bitcast are unsafe; `@safe` rejects any unsafe block or unsafe operation with `SAFE_VIOLATION` priority |
| Annotations | `frontend/sem*.c` | function/parameter/field positions, unknown/duplicate/conflict, `@unsafe`/`@safe`/`@fast` exclusion, `@fast_math`/promise placement, `@inline`/`@noinline`, `@align`/`@range` endpoint constants per §8.6 (`@range` `lo`/`hi` same-type integer constants; `@align` `N` a positive power of two checked by W-bit address width), resolved by the SEM const resolver (fixed binary32/64 rules), `@padding`; parameter annotation placement is decided from the syntactic type (bare `NAME` is a struct, `ptr<T>` is a pointer; unresolved names do not suppress placement); promise-content violations are not static rejections |
| CT evaluation | `frontend/ct.h`, `ct.c`, `runtime/semantics.c` | runs only after every SEM buffer is empty and the type table is frozen; starts enum explicit values, module `const`/`static var` initializers and local `const` initializers in `module_order`, using grammar source order within each module (enums, module value declarations, then function/program locals); demand dependencies may evaluate a later root early; §3.10 allowlist and the shared §6.3-§6.6 strict semantic core (one implementation with the VM, mapped to the six `TC_CE_CONST_*` codes); successes and failures cached; the first failure is attributed to its target declaration and stops CT; no cascade |
| IR finalization | `frontend/irgen.h`, `frontend/irgen*.c` | materializes `TcIR`/`TcUnit`/`TcBlock`/`TcInstr` from the frozen type table, layout, CT results and parse IR; operand field paths become base vreg + field indices; labels/switch targets carry block ids; named call/make arguments survive; aggregate const values inline as a use-site `make`; no object is created for a `const`; static/Frame object tables and per-profile offsets |

The type table is frozen after SEM.  CT and IR finalization run after the freeze
and use read-only type lookups (`tc_type_ptr_find`/`tc_type_fnptr_find`/
`tc_type_struct_find`) so a frozen table is never mutated.  VM and AOT consume
finalized `TcIR`; SEM's CFG/DI facts are materialized as explicit `TcBlock` edges
during IR finalization.

Enum nominal identity uses a private `TcEnumDef` side table and a unique
struct-tagged `TcType` node during SEM. After SEM succeeds and before the type
table is frozen, `tc_type_table_lower_enum()` changes only that node's
representation tag to the fixed-width underlying integer while preserving
pointer identity. Pointer/fnptr types and struct fields therefore reuse the
same lowered representation without changing frozen IR layouts. Enum variant
values are stored as width-masked underlying bit patterns; auto-increment is
computed modulo the underlying width after the standard overflow check, so a
signed `-1` advances to zero before duplicate-value detection.

IR instruction arrays use arena-backed geometric growth (initial capacity 8).
A private per-block capacity sidecar keeps the frozen `TcBlock` layout unchanged;
`TcBlock.n` remains the logical instruction count. Appending copies the new
instruction by value, and any previously retained `TcInstr *` becomes invalid
when that block grows. Capacity and allocation-size overflow are an internal
implementation error; allocation failure follows the common OOM path.

### Current implementation conventions

- `TC_CE_OPERAND_COUNT` always reports at the instruction mnemonic, including
  type-argument shape, operand-kind and no-result-LHS violations.
- Parameter annotation placement is decided from the syntactic type: a bare
  `NAME` is a struct, not a pointer; unresolved names do not suppress placement
  diagnostics.  A misplaced `@align`/`@nonnull`/`@no_alias`/`@range` reports
  `TC_CE_ANNOTATION` at the annotation token; only a syntactically valid
  pointer placement reaches the `@align` N check (N token on failure).
- A `const`/`static var` initializer is checked against the §3.10 positive
  allowlist before instruction checks: an unlisted op reports `CONST_FORM` at
  the opcode, an op with a mode/volatile suffix reports at the suffix token,
  and a `bitcast` involving a pointer/`fnptr` type reports at the opcode.
  A value reference inside the initializer must resolve to a `const`; a
  `var`/parameter/`static var` reference reports `CONST_FORM` at the target
  token (including `make` field values and nested operands).
- Named operands are accepted only for `make` fields and direct `call`
  arguments; `call_indirect` named arguments are `UNKNOWN_ARGUMENT`, and a
  named function/`fp` target or type argument is `OPERAND_COUNT`.
- If positional and named call arguments or make fields are mixed and the
  argument/field set would otherwise be complete, `ARGUMENT_ORDER`/`FIELD_ORDER`
  is reported at the first *named* argument/field.
- Module layout/type definitions use an iterative dependency-first DFS postorder over the
  import DAG; diagnostics still use `module_order`. Module identity lookup, duplicate
  member/field/label/local checks and reverse topological ordering use hash tables or a
  deterministic min-heap rather than quadratic scans. The 4096-diagnostic budget is an
  implementation error, not a language diagnostic.
- `Self.S` is not type syntax (`Self` is a keyword, not `IDENT`); type
  parameters do not accept `Self.*`. Qualified imported type names use
  `m.S`.
- CFG/DI nodes are source statements (instructions, `var`, `const`, `label`);
  `unsafe` markers are lexical only.  A unit is built and discarded per body;
  units never share nodes, edges, reachability or DI state.
- Call diagnostics carry a call-site id and the §8.8.2 phase
  (`TARGET` → `SAFETY` → `RESULT_SHAPE` → `ARGUMENTS` → `RECEIVER`), so call
  safety precedes LHS/argument checks at one call.
- `@range` endpoints record `TcParam.lo`/`hi` bit patterns; `@align` records
  `TcParam.align` (both full 64-bit fields).  Endpoint values are SEM facts:
  literals and const paths are evaluated by the SEM const resolver (literals
  including `inf`/`nan`, prior/`Self.K`/`m.K` references, const struct field
  reads, integer pure expressions including the six comparisons, `sizeof`,
  numeric/bool `cast`/`trunc`/`bitcast`, and scalar
  float arithmetic/conversion forms including `mod` and int-to-float chains),
  then validated and recorded.  Invalid values report `TC_CE_ANNOTATION` at
  the endpoint token.  Floating evaluation uses fixed binary32/binary64 bit
  rules, not host `fenv` or `long double`: cross-type NaN becomes canonical
  quiet NaN, exact subnormals retain their value, and strict invalid/overflow/
  underflow cases return unresolved so CT reports `TC_CE_CONST_*`.  SEM does
  not wrap and does not emit an annotation diagnostic.
- `MISSING_ARGUMENT` points its related position at the earliest missing
  parameter declaration (call mnemonic stays primary); `DUPLICATE_ARGUMENT`
  relates the first duplicate.
- A `void` call used as a value/target reports `TC_CE_VOID` at the call
  mnemonic, because the call site has no `void` token; the callee signature is
  not used as the primary position.
- A `switch` integer literal selector has no declared expected type; it is
  typed by its own source type (`int64` without suffix, `uint64` with `u`) and
  range-checked before the integer-selector check.
- Duplicate labels and malformed branch/switch forms use conservative
  fallthrough edges; they do not suppress DI or `MISSING_RETURN`.  A valid
  branch whose target label is absent keeps the unresolved edge out of the CFG;
  DI and `MISSING_RETURN` are evaluated on the known edges, so an earlier
  diagnostic on a known path may win over the label error.  Name, type, safety
  and construct checks still run for every statement.
- Direct call target errors precede call safety; `call_indirect` resolves its
  `fp` operand before the instruction-level safety check.  Other unsafe
  memory/pointer instructions check their unsafe context at the mnemonic before
  operand shape, so a malformed `load`/`store` in safe code reports the unsafe
  diagnostic first.

### 0.0.54 frozen target internals

These are internal target contracts migrated from the frozen 0.0.54 standard.
Implementation status is summarized in the status table below: G17a/G17b/G17c
product behavior is implemented, while G17d remains unimplemented.

- Type identity uses interned type objects (kind plus parameters). Symbols,
  bindings, values and analysis expectation types hold stable shared type
  pointers; kind tags are projections only and never replace a complete type.
  `ptr` element types, `fnptr` signatures and struct ids live in the type
  parameters. Declaration and conversion target types are interned during SEM;
  the table is read-only to CT, VM and AOT after SEM. W-dependent sizes,
  layouts and address attributes are computed from the bound profile and are
  never cached in a type object. Enum nominal facts remain available to SEM
  and CT even if lowering replaces the value representation before IR freeze.
- Private intrinsic IR signatures use only TC core types. File byte strings
  use `ptr<uint8>`; sizes, alignment and raw addresses use `usize`; bit
  patterns use fixed-width integers. `noreturn` is a terminator attribute, not
  a result type, and a no-result intrinsic has result type `void`. An intrinsic
  has at most one `dst`: read returns a zero-extended `uint64` bit pattern and
  traps `TC_RE_IO` on failure; write has no result and traps `TC_RE_IO` on
  failure; platform exit/trap return `void` and are terminators. Narrow signed
  values use their low-width two's-complement bits, bool is 0/1, and F32 uses
  only the low 32 bits. VM and AOT share these extension rules.
- `TC_ASM` has no `dst` result: its type is `void`, its destination is
  `TC_OP_DISCARD`, and `tc_instr_has_result()` is false. The implicit LHS and
  explicit `out`/`inout` operands remain in auxiliary operand order and are
  written back by the backend after normal return. `TC_ASM` is not a
  terminator. For `imm`, `imm_value` stores a 64-bit two's-complement bit
  pattern: unsigned and non-negative signed values are zero-extended, while
  negative signed values are sign-extended. `imm_type` preserves source type
  and signedness; backends render the mathematical value, not `imm_value` as
  an unsigned number.
- Intrinsic state is classified: input/output failure maps to `TC_RE_IO`, actual
  OOM remains implementation resource failure (70), and invalid id/signature/
  argument/dispatch is `INTERNAL` (71). `TC_INTR_RT_PLATFORM_EXIT` accepts only
  code 0; any other value is internal failure 71. Registry ids, entry layout,
  dispatch and helper calling conventions remain private implementation details.
- The pre-link raw-asm object audit distinguishes `U_asm`, `U_compiler`,
  `D_compiler`, `D_runtime` and the ordered `asm_external_symbols` set `A`.
  It requires `U_asm ⊆ A`, `RawAsmDefs = ∅`, `RawSectionRefs = ∅`,
  `U_compiler ⊆ D_compiler ∪ D_runtime`, and `RawReservedRefs = ∅`.
  `RawAsmDefs` excludes backend-generated `.Ltc_asm_*` managed labels;
  `RawSectionRefs` includes `STT_SECTION`, section names and dot-symbol
  candidates, including resolved forms without relocation; `RawReservedRefs`
  covers raw reserved-namespace references. `U_asm` comes from raw relocation
  provenance or equivalent lexical scanning, never from the object-level
  undefined-symbol set, and local relocation symbols are excluded.
- Only assembler-generated LOCAL mapping symbols are exempt. A same-named
  GLOBAL UND introduced by raw asm belongs to `U_asm`. Entities that cannot be
  distinguished by binding, type, section, relocation symbol index and source
  mapping fail closed as `INTERNAL` (71). Non-source raw weak/common definitions
  fail closed as `UNAVAILABLE` (70); undefined weak references are not retained.
  Entity classification, literal-pool/relaxation handling and source-mapping
  mechanisms are implementation-defined but may not relax these invariants.

### Compile-time evaluation and finalized IR conventions

- Stage flags: `--syntax-only` = root-module LEX/SYN (imports are not loaded);
  `--sem-only` = LEX/SYN/IMPORT/SEM;
  `--static-only` = all static stages through CT and IR finalization; none
  claim a valid program (no VM/AOT execution).  A normal `tc-vm` invocation
  runs the reference VM; a normal `tc-aot` invocation emits target assembly,
  or exits 70 without publishing an artifact when the selected platform
  instance is outside the implemented capability (word size or device policy).
- CT startup order is `module_order` then module source order.  A referenced
  `Self.K`/`m.K`/local const is evaluated first; initializer references are
  left to right and `make` fields in written order.  Every declaration is
  evaluated at most once; success and failure are cached.  The first failure is
  reported at the target declaration (name token) and stops CT; referencing
  declarations contribute no cascade diagnostic.
- CT values are scalars (own-width bit pattern) or struct field trees.  The
  strict error mapping is §3.10: signed integer/float overflow and strict
  `shl` overflow → `CONST_OVERFLOW`; integer/strict float division or `mod` by
  zero → `CONST_DIV_ZERO`; negative shift count → `CONST_SHIFT`; strict float
  invalid/NaN input → `CONST_FLOAT_INVALID`; strict float underflow
  (tininess after rounding and inexact) → `CONST_FLOAT_UNDERFLOW`;
  non-representable `cast` → `CONST_CAST`.
- Floating evaluation uses fixed binary32/binary64 operations with
  `FLT_EVAL_METHOD == 0` and `-ffp-contract=off`; exact subnormal results do
  not underflow, and float→float `cast` overflow is `CONST_CAST` while
  underflow to zero/subnormal is legal (standard §6.6.1).  Pointer/fnptr
  `bitcast` never reaches CT (SEM `CONST_FORM`).
- `TcConst.bits` stores the scalar bit pattern in its own width, zero-extended
  into 64 bits; consumers must ignore higher bits for narrower types.  Struct
  consts use `TcInitImage` (field offsets, `@padding` zero bytes, bool
  0x00/0x01, profile endianness).  `static var` init images use the same
  encoding; `TcObject.init` points at them.
- Static object layout: modules in reverse topological order of the import DAG
  (importers first, same layer broken by `module_order`), then module source
  order; each object is aligned to W/8 bytes; program top-level `var` and
  `static var` share the static region.  Frame objects are appended in unit
  order and laid out per unit with params first, then `var` declarations.
- Final IR operand conventions: a field operand is `{base vreg, field index
  path}`; `TC_OP_LABEL` and `switch` targets carry the **target block id**;
  `call`/`call_indirect` put the function/fnptr operand in `args[0]`;
  `sizeof` carries its type in `instr.type` with no args; `funcaddr` records
  the resulting `fnptr` signature in `instr.type`; `addr` keeps its target in
  `args[0]`.  Named call/make arguments keep `TcArg.name`; all other operands
  carry no source names.
- A reference to a scalar `const` is inlined as a `TC_OP_CONST`; a reference to
  an aggregate `const` emits a synthetic `make` (recursively for nested
  aggregates) immediately before the use and passes the temp vreg.  A `const`
  never owns an object; `TcIR.consts` contains only successfully evaluated
  module `const` declarations.
- Every `TcFunc.body` points into the final `TcIR.units` array at the unit
  whose `func_id` is that function's id (body pointers are fixed up after the
  unit array stops growing).
- `tc_ir_print()` is a stable, deterministic text dump for tests/debugging;
  it is not an input format and does not define semantics.

### Runtime and VM conventions

- The VM executes one finalized `TcIR` with the profile bound to that IR.  A
  target address is `profile.region[kind].base + object.offset`; host pointers
  are never language values and never leak into target integers.
- `TcIR.objects` contains one base object per `var`/parameter/`static var`.
  The VM clones static objects at setup, frame objects on every call, and
  appends field sub-objects recursively from `TcStructDef` offsets.  A field
  sub-object inherits its ancestor's writability, so a write through a
  parameter's field is `TC_RE_WRITE_PROTECTED`.  Frame clones are appended in
  call order and truncated on return; static clones remain for the whole run.
- Static objects are preloaded from `TcObject.init` (padding/endianness already
  encoded by CT); program `var` storage starts zeroed and is initialized by the
  program's own instructions.  Frame storage is zeroed per call; DI guarantees
  that accepted programs do not read it before initialization.
- `addr` produces a pointer into a live object/sub-object.  Load/store/memmove
  and `ptradd`/`ptrsub` check null, code/outside, device policy (pure
  arithmetic traps under `TC_DEV_REJECT` or outside the device window), read-only parameters and (in
  `checked_build`) object bounds before modifying anything.
  Unaligned multi-byte accesses read and write bytes in profile endianness
  (§13.2 profile contract), so byte-offset stores and loads reconstruct the
  same value in the VM and on every target.
  Contiguous struct fields are **separate sub-objects**, not an `n`-element
  array of the field type; `memmove T` with `n>1` across sibling fields is
  outside a single live object and therefore UB.  A field one-past pointer is
  still within that sub-object's `[start, one-past]` interval, so `ptradd`
  offset 0, `ptrsub` back into the field and `ptrdiff` against the field start
  are defined; entering the adjacent field through such a pointer is not.
  Out-of-object, one-past dereference and dangling accesses are UB: release may
  continue within the region's host backing, while `checked_build` reports
  `TC_RE_ADDR_UNAVAILABLE` and never changes the defined-program set.
- A checked build also tracks defined bytes for static and frame objects:
  initializer-image bytes start defined, `var` storage starts undefined, and a
  committed scalar/aggregate write marks its range; a pointer-mediated load or
  `memmove` source with undefined bytes reports `TC_RE_ADDR_UNAVAILABLE`.
  Name-based accesses need no runtime fact because static DI already proves
  initialization.  The object checks are address-range based and do not track
  pointer provenance: an access is resolved against the object that fully
  contains its byte range (a containing struct wins over a smaller sibling
  field), so legal accesses into padding or across sibling fields of one object
  are accepted.  UB that happens to remain inside some live object (forged
  provenance, adjacent-object aliasing, a reused frame slot) may go undetected;
  this is permitted for an optional checked build and never relaxes a mandatory
  trap.  This address-range model is the accepted checked-build design for both
  hosted and freestanding targets: AOT emits the object descriptors and shadow
  into the target image, so baremetal does not depend on a host object table.
  Precise pointer provenance is not part of the 0.0.46 checked ABI; adding it
  would change pointer representation or add a side table and is left to a
  future target/profile design.
- Function addresses are unique: `code_base + (func_id + 1) * 16`.
  `funcaddr`/`funceq`/`funcne` use those values; `call_indirect` maps a non-null
  address back to its function.  A typed null `fnptr` reaches the runtime and
  reports `TC_RE_NULL_FUNCTION_POINTER`; an untyped `nullptr` operand remains a
  static `LITERAL_TYPE` because no signature can be inferred.
- `D` counts active function calls, not the top-level program.  A call checks
  `depth == D` before creating a frame and increments on entry; `return`
  decrements.  Tail calls are not optimized and cannot change the count.
- Built-in reference profiles (documented environment definitions, standard
  §13.1; implementations may choose other values): `aarch64-linux-user` is
  W=64, little-endian, device base `0x20000000` size `0x100000` with
  `TC_DEV_REJECT`, D=512; `aarch64-baremetal` is W=64, little-endian, device base
  `0x09000000` size `0x100000` with `TC_DEV_VOLATILE`, D=256;
  `arm32-baremetal` is W=32, little-endian, device base `0x40004000` size
  `0x1000`, D=32; `riscv32-baremetal` is W=32, little-endian, device base
  `0x10000000` size `0x10000000`, D=64; `w32` is W=32, little-endian, device
  base `0x20000000` size `0x100000` with `TC_DEV_REJECT`, D=256.  All use
  `TcExitPolicy` normal 0 / first-trap 1.  Frame storage is host-backed in the
  VM; the AOT target additionally enforces the target stack budget
  (`frame_total * (D+1) <= stack_size`) before emission.  Frame, temporary,
  static and argument-copy layout arithmetic uses checked unsigned operations;
  any overflow is an implementation error before artifact publication.  A
  program with a large static frame footprint can therefore execute on the
  host-backed VM and be rejected by AOT with the implementation error (exit 71);
  this is an implementation resource boundary, not language behavior.  The reset entry
  zeroes `__bss_start..__bss_end` before `tc_main`, so ELF and flat images both
  start with zero runtime state.  The trap/exit record buffer is 8192 bytes so
  practical source paths retain the `TC-EXIT` line.  A 900005-byte static object measures 900016 bytes on AArch64 and
  900012 bytes on the 32-bit targets, leaving limited room under the 1 MiB
  static limit; the 1 MiB input image is the semihosting/ARM32 test loader
  seam, while `aarch64-baremetal` and `riscv32-baremetal` use their UART0 byte
  stream for stdin.
  Increasing either limit requires a profile/linker re-layout and a fresh gate.
  If a program's static frame footprints exhaust the profile region before `D`,
  the VM reports `tc_error_internal` (exit 71): physical stack exhaustion is an
  implementation error, never a language diagnostic.
- Runtime trap spans use `TcInstr.span`, the opcode token that identifies the
  triggered instruction (the same anchor used for instruction-level static
  diagnostics); `tc-vm` executes a normal invocation and prints the first trap as
  `<file>:<line>:<column>: error[RT]: <TC_RE_*>: <print-name>` on stderr; the
  exit status is the profile's `trap_status` (1), while normal termination uses
  `normal_status` (0).  `--checked` sets `checked_build`; `--opt` is accepted
  but the zero-pass baseline keeps O0/O2 identical.  `tc-aot` applies the same
  first-diagnostic pipeline and then emits full target assembly.
- I/O uses the `TcIoSink`/`TcIoSrc` seams: one write call per `write`/
  `writeln` record (newline included), no partial record on failure, and the
  hosted VM flushes each record so a closed/full stdout reports `TC_RE_IO` at
  the failing instruction.  LEX invalid UTF-8 carries the 0-based byte offset
  through both frontend and analysis diagnostics and prints it as an additional
  `note: invalid byte offset N` on every diagnostic path.  `read` parses a complete
  whitespace-delimited token before committing its
  target.  Output formatting uses the exact decimal renderer, not host
  `printf`.
- The core creates no heap objects: there is no language heap API.  Heap-region
  addresses that are not language objects are reported as `TC_RE_ADDR_UNAVAILABLE`
  rather than being accessed through the host; this is a safety fallback for UB,
  not a language guarantee.

### AArch64 backend and toolchain conventions

- Scope: W=64 `aarch64-linux-user` and `aarch64-baremetal` platform instances.
  All 51 base opcodes, AOT-only raw asm, private-intrinsic lowering and all value types are covered: integers/bits/comparisons,
  floats, conversions, pointers/objects, `struct`/`make`/`copy`/`memmove`,
  direct and indirect calls, `funcaddr`/`funceq`/`funcne`, `sizeof`,
  `read`/`write`/`writeln`, control flow and `trap`.  The hosted semihosting
  instance requires `TC_DEV_REJECT`; `aarch64-baremetal` implements all four
  device policies.  An unsupported word size or platform capability is an
  implementation capability error: `tc-aot` exits 70 before publishing any
  artifact.
- ABI: AAPCS64.  Integer/pointer/bool/fnptr arguments use x0-x7, float32/float64
  v0-v7; a homogeneous float aggregate uses one v register per member; other
  composites of at most 16 bytes use consecutive x registers.  A composite
  larger than 16 bytes is replaced by a pointer to a caller-made copy: the
  pointer occupies one x register (or an eight-byte stack slot when x0-x7 are
  exhausted), and the copy lives in the call's outgoing area.  HFAs and
  at-most-16-byte composites that do not fit their register class go by value
  on the stack.  Returns use x0/x1, v0-v3 for HFAs, or an x8 indirect result
  pointer for composites larger than 16 bytes; the callee copies an indirect
  argument into its own parameter object before the body runs.
  Narrow integers are sign- or zero-extended in registers according to their
  signedness and stored at their declared width; bool storage is 0x00/0x01; sp
  stays 16-byte aligned.  x19/x20 hold the
  frame/static bases and x29/x30 form the frame record; every function saves
  them.  A call checks `depth < D` before `bl`/`blr` and increments, then
  decrements after return (the top level is not counted).  Direct-call parameter
  annotations are optimization assumptions and are never checked at runtime.
- ABI reference and scope: the AArch64 mapping follows AAPCS64 (LP64) and the
  ARM32 mapping follows the base AAPCS32 PCS, as published in the ARM ABI
  [2024Q3 release](https://github.com/ARM-software/abi-aa/releases/tag/2024Q3);
  the 2021Q1 Rule C.4 clarification for over-aligned HFAs is part of that
  reference.  The RISC-V 32 mapping follows the base integer calling
  convention of the RISC-V ELF psABI v1.0 (ILP32, soft-float argument passing).
  The TC type system has a compact layout and no over-aligned types,
  bit-fields, vector types or variadic functions, so C ABI forms that require
  those source constructs are outside the TC ABI mapping; `@align` is a
  pointer-parameter precondition, not a type-alignment attribute.
  `TcABIDesc` fields are validated profile metadata: the AArch64 backend
  requires `composite_max_bytes=16`, `hfa_max_regs=4` and `stack_align=16`,
  the ARM32 backend requires `composite_max_bytes=4`, `hfa=0` and
  `stack_align=8`, and the RISC-V backend requires `composite_max_bytes=8`,
  `hfa=0` and `stack_align=16`, matching the fixed classifiers.
- Layout: each vreg has a stack slot; frame objects keep `TcObject.offset`
  relative to the frame base, static objects keep their in-region offset in one
  emitted byte array, temporaries follow the object area, and frame size is
  rounded to 16 bytes.  Absolute region bases are chosen by the platform/loader
  instance; VM and AOT agree on in-region offsets.  Every frame registers its
  object descriptors (base objects plus field sub-objects, with a deterministic
  type id) with the runtime, so memory helpers can apply the same object rules
  as the VM.  Outgoing argument areas are allocated below the frame base per
  call; a frame's total footprint is checked against the profile stack budget.
- Static data is the concatenation of `TcObject.init` images at their object
  offsets; program `var` storage starts zeroed and is initialized by the
  program.  The `.data` bytes are the same image the VM preloads.  The static
  layout must fit `profile.region[TC_REG_STATIC].size`; exceeding it is an
  implementation error (`tc_error_internal`, exit 71) in both tools, never a
  language diagnostic.  A checked build adds per-frame and static defined-byte
  shadows; the emit-time checked flag is the platform constant
  `__tc_rt_checked`.
- Emitted code calls the freestanding runtime for floating arithmetic,
  conversions, object/pointer memory operations, I/O and first-trap reporting.
  The runtime archive is compiled from the shared semantic core, formatter,
  token reader, decimal converter, arena and a target platform seam; it is
  freestanding (no libc) and contains its own allocator for runtime-private
  buffers only.  The platform seam supplies stdout, a short-read stdin source
  (UART0 framing on `aarch64-baremetal`, loader image on the semihosting/MPS2
  instances), the exit record and termination.  ARM32 adds word-pair scalar wrappers and ARM EABI division/
  memory helpers.  Traps use the span of the triggering instruction and the
  same 15 `TC_RE_*` codes as the VM. The target frame table is compiled per
  profile as `D+1` entries. Runtime-private integer and floating arenas are
  separate 64 KiB/384 KiB objects; input token growth stops at 16385 bytes
  including NUL and replay at 16640 bytes. The fixed runtime allocator requires a
  16-byte-aligned arena and returns 16-byte-aligned payloads; its aligned header
  size is included in all split, free and realloc calculations. Invalid arena
  arguments are rejected. Allocator-aware initialization and decimal conversion
  return `TC_RT_INVALID_ARGUMENT` for private contract
  violations and `TC_RT_OOM` for allocation failure; target contract violations
  use the `TC-INTERNAL` record and exit 71 rather than a language trap.
- Core `read`/`write`/`writeln`/`trap` and top-level normal termination lower to
  private runtime intrinsics. A write intrinsic carries its value as a
  zero-extended `uint64` bit pattern; IRgen materializes the required bitcast
  and unsigned widening temporaries. A backend may fold a single-use
  same-width bitcast into the write only when the intrinsic tag type matches
  the original source type. A top-level `br_if` whose false edge reaches EOF
  receives an explicit platform-exit block. Large-frame floating-state and
  scratch accesses use address-generation sequences instead of out-of-range
  load/store immediates.
- Toolchain: emission is deterministic; clang (`-target` from
  `tc_aot_target_triple`) assembles, `ld.lld` links with the bundled
  freestanding runtime and linker script, with `--icf=none` so distinct
  function entry addresses stay distinct.  The image is a target ELF with a
  `_start`/reset entry; linker symbols describe code, static and stack regions.
  `--emit=flat` emits raw bytes starting at the linker script's lowest load
  address (AArch64 `0x40000000`, ARM32 `0x0`, RISC-V `0x80000000`); the caller
  supplies the load address for a flat image.
  Platform instances are `aarch64-linux-user` (qemu-system-aarch64 +
  semihosting), `aarch64-baremetal` (PL011 UART0 stdout and framed stdin,
  UART1 exit record, PSCI SYSTEM_OFF), `arm32-baremetal` (qemu-system-arm
  MPS2 AN500, semihosting stdout, CMSDK UART0 exit record) and
  `riscv32-baremetal` (qemu-system-riscv32 virt, NS16550A UART0 stdout and
  framed stdin, semihosting exit record, SiFive test finisher).  There is no
  EL0/Linux-user runtime yet.  `read` consumes the platform stdin seam: on
  `aarch64-baremetal` and `riscv32-baremetal` it is the UART frame (`TCINTCIN`,
  an 8-byte little-endian length and the payload); on the semihosting/ARM32
  instances it is the loader-provided `__tc_input_image` (8-byte little-endian
  length followed by bytes).  Both return short reads of at most four bytes and an
  empty stream is EOF; the loader image window is 1 MiB.  SYS_WRITE0's return value is undefined (qemu fills
  it with a fixed sentinel) and is not interpreted.  These are
  platform-instance facts, not language semantics.  The device/heap region
  constants are emitted from the bound profile.  The hosted semihosting instance
  accepts only `TC_DEV_REJECT`; the baremetal instances implement all four device
  policies.  No profile creates heap objects.
- No register allocator: values live in stack slots and x9-x19 are fixed
  temporaries.  Frame size is capped at the profile stack budget; exceeding it
  is an implementation error.  Scalar accesses to struct fields are emitted
  byte-wise, so compact struct layout never depends on target alignment.

### Deferred decisions

- Integer `-0` in an unsigned expected type is an explicit negative literal and reports
  `TC_CE_LITERAL_TYPE`; see the language standard §2.4.
- Heap objects created by the runtime library are not exposed to core programs;
  heap-region addresses that are not language objects report
  `TC_RE_ADDR_UNAVAILABLE`.  The allocator seam stays private.  The 0.0.54 plan is
  manual typed `alloc`/`free`; it does not introduce GC, reference counting,
  finalizers or automatic reclamation.  See the
   [0.0.51–0.0.61 development goal plan](../docs/plans/TC开发目标规划-0.0.51-0.0.61.md).
- Strict `and`/`or` evaluation is auditable only through emitted assembly: the
  VM evaluates both operand loads unconditionally, and TC operands are pure
  (§1 forbids nested expressions), so differential execution cannot observe a
  short-circuiting AOT lowering.  Asm-shape checks for strict evaluation are a
  later-stage verification item, not a 0.0.46 gate.

## Non-frozen implementation status

Current implementation status:

| Item | Status |
| --- | --- |
| opcode arity/shape/type/mode table | implemented |
| security table (unsafe instruction/call set) | implemented |
| type equivalence/conversion/literal algorithms | implemented |
| struct layout/`sizeof` computation | implemented |
| CFG/DI fixed-point and return reachability | implemented (internal per unit) |
| CT allowlist/evaluation/caching | implemented |
| final `TcInstr`/`TcIR`/`TcUnit` materialization and printing | implemented |
| heap/runtime-library objects | not implemented; planned for 0.0.54 as manual `alloc`/`free` |
| AArch64/ARM32/RISC-V lowering, ABI and frame layout | implemented (W=64 and W=32) |
| checked build (VM, AArch64, ARM32 and RISC-V) | implemented |
| freestanding/bare-metal platform instances, 32-bit backends | implemented |
| 0.0.48 runtime-size tooling and arena prototype | implemented as host-side test tooling |
| build-tree test toolchain manifest and closeout runner | implemented as test infrastructure |
| automatic adversarial-coverage, full-adversarial, review and closeout gates | implemented in AGENTS/StepCode/CI/PR workflow |
| 0.0.48 4 KiB alignment, section GC and explicit roots | implemented |
| bounded test parallelism, native process snapshots, incremental mutation builds and optional metrics | implemented as test infrastructure |
| 0.0.48 runtime modules, type-specific helpers, per-function sections, `D+1` frames, dual arenas and bounded input/decimal buffers | implemented |
| 0.0.48 S11 artifact/determinism, size/dependency gates and adversarial validation | implemented; released; G12 PASS |
| ARM32 frame registry return balance | implemented; every emitted function leaves its runtime frame before restoring the machine frame |
| 0.0.49 backend-efficiency evidence tooling | implemented as host-side test tooling; no product lowering pass |
| 0.0.49 target_caps/opt_facts/frame_analysis/opt_report | implemented as host-only tc_core modules; consumed by lowering and `--opt-report` |
| 0.0.49 backend efficiency | implemented; G13 PASS; released |
| 0.0.50 raw asm and private intrinsics | raw-asm frontend/SEM, `TC_ASM` IR/linemap, three-backend lowering, source-mapped object audit, private external-symbol allowlists, core intrinsic lowering, VM/AOT parity, reserved heap rejection and explicit top-level conditional exit implemented; product suites implemented; G14 PASS and released |
| 0.0.50 release-gate hardening | strict C11/POSIX declarations, literal-pool/mapping-symbol/ELF REL addend audit, indexed raw-line/label/range/token lookups, scale regressions, CI required-tool/tracked-fixture checks, observation-cleanup error domains, mutation-kill classification and upward-only environment-B0 calibration implemented |
| 0.0.51 release orchestration | Release waits for successful tag CI and ASan runs with a bounded timeout; candidate bundles depend on the macOS host job; already-published releases are rejected before rebuild or asset replacement |
| 0.0.52 frontend-memory tooling and optimization | default-off host statistics, deterministic fixtures/reports, stdio/TTY preflight, parse/DI/lifecycle optimization, retained indexes, stable CT results, deep IR freeze, reproducible builds, W32/W64 DI and evidence bundle v2 implemented; G16a/G16b PASS and released in v0.0.52 |
| 0.0.53 compile-performance architecture | deterministic fixtures/reports, private operation/resource counters, frontend local/member/field/CT/IR/label indexes, direct mappings, telemetry, shared dynamic AOT source-file tables, Bfc/fit reports, formal mutations and evidence-bundle tooling implemented; G16c PASS with active evidence commit `9849e3f56884e9772332f6a8f2d0571094b5acd4` and annotated rollback tag `gate-v0.0.53-g16c-corrective-4`; the G17 prerequisite is satisfied |
| 0.0.54 release catalog and evidence | tooling for the frozen M0 v2 contract is implemented: the release-train catalog records immutable gate evidence references; Gate/Phase/Release Evidence are separated; G17 verification checks typed contract files, provenance artifact hashes, closeout state and annotated tag-to-commit binding; measurement-host report derivation is available; Release Evidence dispatches candidate CI/ASan and release tags do not rerun the full CI/ASan matrix |
| 0.0.54 language/G17 M0 v2 | language 0.0.54/contract 3, source-root/package identity, dotted module paths with legacy single-import compatibility, deterministic ordered import-prefix indexes shared by SEM/IRGen, minimal enums, conditional compilation, 95-code diagnostic table and G17a/G17b/G17c/G17d PhaseSpec/schemas frozen; G17a/G17b/G17c product behavior and signed evidence are complete; G17d product implementation not started |
| 0.0.54 G17c contracts | closed condition environment, `cond_expr`, directive/Token selection, conditional imports, source-span preservation, deterministic selected-Token identity and four conditional diagnostics are implemented; focused tests, independent oracle and six formal mutations pass; signed gate evidence and annotated tag are complete and the catalog records G17c as passed |
| 0.0.54 G17d contracts | SLI/type-descriptor/metadata/object-handle/allocator schemas define typed alloc/free, per-profile type layouts, internal slot generations, bare-pointer no-provenance limits, checked shadow and explicit heap/metadata budgets; product implementation not started |
| resource-aware acceptance and closeout reuse | `TC_TEST_JOBS`/CTest resource groups, deterministic acceptance sharding/resume, JSON/JUnit evidence, timing reports and identity-matched closeout gate reuse implemented as test infrastructure |

Changing a frozen structure requires a contract review, updating this file, the
L0 tests and the coverage matrix in the same change.
