---
name: run-tests
description: >-
  Configure, build, run, and troubleshoot TC-Compiler tests. Use for fast or full
  runs, CTest selection, failing-test investigation, compiler-change validation,
  determinism or performance checks, and coverage lookup, including Chinese
  requests such as 跑测试, 测试失败, 怎么验证, 运行哪个 CTest, 全量测试, 确定性测试.
---

# Run TC-Compiler Tests

Use [tests/README.md](../../../tests/README.md) as the current test index and
[AGENTS.md](../../../AGENTS.md) as the validation and closeout policy. Do not
rely on historical scripts or copied test counts.

Apply the [implementation-evidence constraint](../../constraints/implementation-evidence.md)
when choosing or interpreting tests. A passing count, ID union, manifest parse or
static shape check does not prove product behavior. Record what real artifact the
test consumes, what independent observation it makes, and which evidence level
the result supports.

Apply the [token-efficiency constraint](../../constraints/token-efficiency.md) to
long test and debug runs. Do not poll background jobs, batch related probes, and
keep command output bounded.

## Configure and build

```sh
cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang
cmake --build .tmp/build
```

The default gate configuration expects the AOT toolchain and QEMU dependencies.
See the dependency list in [tests/README.md](../../../tests/README.md) before
changing configuration. `-DTC_ENABLE_AOT_TESTS=OFF` is a reduced developer
configuration, not a full gate run.

Optional development acceleration uses Ninja and ccache/sccache. Install them
with the platform commands in [tests/README.md](../../../tests/README.md), then
use `python3 tests/run.py --preset macos-dev-cache --parallel`. Formal evidence
builds keep `TC_COMPILER_CACHE=OFF`; caching does not change test semantics.

## Choose the smallest useful run

| Goal | Command |
| --- | --- |
| Fast regression | `ctest --test-dir .tmp/build -L '^fast$' --output-on-failure` |
| macOS cached development build | `python3 tests/run.py --preset macos-dev-cache --parallel` |
| PR impact selection | `python3 tests/tools/test_impact.py --base <base-sha> --head HEAD --build-dir .tmp/build` |
| Local worktree impact selection | `python3 tests/tools/test_impact.py --worktree --build-dir .tmp/build` |
| Timing report / slowest items | `python3 tests/tools/acceptance_report.py --report-dir .tmp/acceptance --phase ctest --shard-count 4 --top 20 --check` |
| Compiler-cache statistics | `ccache --show-stats` or `sccache --show-stats` |
| One entry by name | `ctest --test-dir .tmp/build -R '^frontend\.unit$' --output-on-failure` |
| Related entries | `ctest --test-dir .tmp/build -R '^(frontend|sem|ct|ir)\.unit$' --output-on-failure` |
| Project and path behavior | `ctest --test-dir .tmp/build -R '^project\.' --output-on-failure` |
| Observation and diagnostics | `ctest --test-dir .tmp/build -R '^(t1\.observe|t4\.diag|toolchain\.diag_json)$' --output-on-failure` |
| Debug info and GDB | `ctest --test-dir .tmp/build -R '^(linemap\.unit|p4a\.debug|t2\.|toolchain\.debug_elf|gdb_|vm\.gdb\.)' --output-on-failure` |
| Adversarial checks | `ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure` |
| Documentation cleanup | `ctest --test-dir .tmp/build -R '^docs\.cleanup$' --output-on-failure` |
| Full local suite | `ctest --test-dir .tmp/build --output-on-failure` |

CTest labels use CTest regular-expression syntax. Quote the expression so the
shell does not interpret it.

For evidence-producing full validation, run core acceptance first and then
closeout so the 48 duplicate CTest obligations can be reused:

```sh
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --shard-count 4 --all-shards --mode single \
  --test-jobs 4 --resume
python3 tests/closeout.py --build-dir .tmp/build
```

Timing fields are distinct: `duration_s` is testcase time, `fixture_duration_s`
is attributed setup time, `effective_duration_s` is their sum, and
`shard_duration_s` is batch wall time. There is no end-to-end timer covering
build, core, gates, closeout and the static checklist. Timing and cache-hit
statistics are observational and must not become undocumented thresholds.

## Direct tool checks

Partial checks are useful for diagnosis but do not prove a valid program:

```sh
.tmp/build/src/driver/tc-vm --syntax-only path/to/source.tc
.tmp/build/src/driver/tc-vm --sem-only path/to/source.tc
.tmp/build/src/driver/tc-vm --static-only path/to/source.tc
.tmp/build/src/driver/tc-vm path/to/source.tc
.tmp/build/src/driver/tc-aot --emit=asm path/to/source.tc
```

A normal `tc-vm` run executes the reference VM. A normal `tc-aot` run emits
assembly; use `--emit=obj|elf|flat` to invoke the external toolchain.

## Test authoring rules

- Keep one observable failure per focused static case unless the test explicitly
  covers diagnostic ordering.
- Expected diagnostics and runtime values must cite the standard or an
  independent oracle; never backfill expectations from compiler output.
- Compare stdout exactly, including newlines and pre-trap committed output.
- Add W32/W64 variants for word-size-dependent behavior.
- Add VM/AOT parity only within the same profile.
- Register new tests in `tests/CMakeLists.txt` and update the relevant test index
  only when the entry point or coverage description changes.
- Put temporary scripts, fixtures, and compiled outputs under `.tmp/`.

## Determinism and performance

S1 sharding is feedback only and never replaces the complete `determinism.s1`:

```sh
python3 tests/determinism/s1_determinism.py \
  .tmp/build/src/driver/tc-vm .tmp/build/tc_adapter.py \
  tests/conformance .tmp/determinism-shard \
  --phase repeated --shard-index 0 --shard-count 8
```

Performance reports are observational. Do not turn elapsed time or RSS into an
undocumented pass/fail threshold.

## Failure triage

1. Run the single failing entry with `--output-on-failure` and inspect its
   command in `tests/CMakeLists.txt`.
2. Reproduce with the narrowest direct tool invocation.
3. Compare the result with the standard clause and the relevant unit test.
4. For VM/AOT mismatches, verify profile, word size, input, stdout, first trap,
   and exit policy before changing code.
5. For output or filesystem failures, check identity, aliasing, reservation, and
   cleanup rules in `src/CONTRACTS.md`.
6. Record missing tools or environment failures explicitly; do not report a
   skipped or reduced run as a full pass.

## Long-running commands

- Start long builds and test runs with `run_in_background` and wait for the
  completion notification.
- Do not repeatedly call `bash_list`, `ps`, or `pgrep` to wait for a child
  process. If readiness must be checked, use one bounded foreground check.
- Batch related probes into one script or command while preserving per-probe
  failures.
- Print summaries, counts, and failing lines instead of complete logs.
- Use `/checkpoint` after long test or debug phases, then `/compact` before
  continuing with unrelated work.

## Closeout

For phase or branch closeout, follow the fixed checklist in
[AGENTS.md](../../../AGENTS.md) and the detailed commands in
[.stepcode/constraints/closeout.md](../../constraints/closeout.md), or invoke `/closeout`. PRs may use
`tests/tools/test_impact.py` for fast/impacted feedback; candidates and closeout
require the complete suite, full adversarial suite and all 51 closing checks.
`tests/closeout.py` reuses 48 identity-matching CTest records and runs three
independent audits in parallel; use `--gates-only` for only the automation gates.
