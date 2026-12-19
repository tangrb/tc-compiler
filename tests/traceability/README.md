# Traceability and structural coverage

This directory implements the traceability skeleton required by the 0.0.46 test
plan §3.6, §7.5, §8 and §10.1, extended by the 0.0.50 development test plan.
It owns the closed 87-code table, generated C diagnostic table and structural
coverage matrix.

## Quick start

```sh
# Fail if generated code/coverage files are stale
python3 tests/traceability/coverage.py --check

# Validate the closed code table and optional C table dump
python3 tests/traceability/check_codes.py \
  --c-table-dump .tmp/build/tests/tc_dump_codes

# Cross-check the standalone harness code table
python3 tests/traceability/check_harness_codes.py
```

All scripts use only the Python standard library, are deterministic, never use
the network and locate the repository from `__file__`.

## Files and responsibilities

| File | Responsibility |
| --- | --- |
| `codes.json` | Closed 87-code table: 72 `TC_CE_*` and 15 `TC_RE_*`, generated from standard §13.3/§13.5.1 and test-plan appendix A |
| `gen_codes.py` | Regenerate `codes.json`; `--check` detects stale output |
| `gen_c_table.py` | Regenerate the C X-macro table and `src/diagnostic/table.c` |
| `check_codes.py` | Validate `codes.json` against the standard and optionally a C table dump |
| `check_harness_codes.py` | Cross-check the standalone harness code table against `codes.json` |
| `coverage.py` | Generate the structural coverage matrix skeleton |
| `coverage.generated.json` | Committed machine-readable matrix |
| `coverage-report.md` | Committed human-readable matrix |

This directory must never add, remove or rename a diagnostic code. Regeneration
is allowed only after a deliberate standard change.

## Commands

```sh
# Regenerate after a deliberate standard change
python3 tests/traceability/gen_codes.py
python3 tests/traceability/gen_c_table.py
python3 tests/traceability/coverage.py

# Gate checks
python3 tests/traceability/coverage.py --check
python3 tests/traceability/check_harness_codes.py

# Optional reports outside the committed skeleton
python3 tests/traceability/coverage.py --out-dir .tmp/build/coverage

# Golden validation and execution
python3 tests/golden/validate.py
python3 tests/golden/run.py .tmp/build/src/driver/tc-vm
```

`check_codes.py` accepts either a TSV file or an executable that writes the TSV
dump to stdout. The dump columns are `code`, `print_name`, `stage`,
`report_stage`, `w_sensitive` and `group`.

## Coverage model

`coverage.py --check` proves that the JSON and Markdown are current; it does not
require every row to be covered before its stage. The current matrix contains
239 items / 665 slots, with 665 covered, 0 uncovered and 0 N/A.

Covered rows include the completed contract, LEX/SYN, IMPORT, SEM, S4
CFG/DI/call/safety/annotation, S5 CT/IR, S6 VM/runtime and S7 differential/ABI
requirements. S9 adds freestanding bare-metal, ARM32 differential/ABI and
profile-isolation evidence; S10 adds RISC-V 32 admission, ILP32 interop,
generated ABI fuzz, implementation limits, checked build, frontend scale,
far-branch, static parity, long-term regression and release-audit evidence.

Stage detail lives in [coverage-report.md](coverage-report.md); gate conclusions
live in [docs/gates/README.md](../../docs/gates/README.md).

## References

- [0.0.46 test plan](../../docs/plans/TC开发测试计划-0.0.46.md)
- [0.0.46 language standard](../../docs/standards/TC语言及编译器标准-0.0.46.md)
- [Testing guide](../README.md)
