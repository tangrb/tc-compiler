# Golden expectations

This directory is the specification-derived golden library for the 0.0.46 language
and 0.0.47 toolchain baseline. It is not a copy of compiler output. Every expectation
must cite the standard or frozen toolchain contract and show an independent derivation.
The current 0.0.50 structural coverage matrix is maintained separately by
[`tests/traceability/`](../traceability/README.md).

## Quick start

```sh
# Validate metadata, derivations and review records
python3 tests/golden/validate.py

# Execute runtime and observation goldens
python3 tests/golden/run.py .tmp/build/src/driver/tc-vm

# Validator positive/negative self-test
python3 tests/golden/selftest.py
```

## Directory layout

```text
tests/golden/
  common/   W-independent expectations
  w32/      expectations instantiated for W=32
  w64/      expectations instantiated for W=64
  validate.py
  run.py
  selftest.py
  review-record.md
```

- `common/` is only for expectations whose observable result is identical under
  both word sizes.
- `w32/` and `w64/` are separate libraries. Never compare a W=32 run with a W=64
  golden, and never fall back from one library to the other.
- A `common/` golden that becomes W-sensitive must be split or moved.
- File names use `<area>_<subject>.golden.yaml`; each file has one globally unique
  `id` following the test-plan pattern.

## Golden schema

Every `*.golden.yaml` must contain the following fields. The validator accepts a
deliberately small YAML subset: block mappings/sequences, quoted scalars and `|`
block scalars.

```yaml
id: TC-LEX-...            # unique
kind: diagnostic          # diagnostic | run | observe
profile: common           # common | w32 | w64; matches the directory
spec: "§2.1 ...; §12.3 ...; §12.5.1 ..."
derivation: |
  Why this is the required expectation, computed only from the standard.
review:
  reviewer: "..."
  reviewer_independent: true
  status: approved
  date: "YYYY-MM-DD"
source: |
  ... TC source ...
expect:                   # required for kind: diagnostic
  stage: LEX
  code: TC_CE_SYNTAX
  primary:
    line: 2
    column: 30
  diagnostics: exactly_one
```

### Diagnostic goldens

`expect` must state `stage`, `code`, the primary 1-based line/column and
`diagnostics: exactly_one`. `related` may list associated positions when the
standard requires them.

### Runtime goldens

Use `kind: run` with `expect.stdout_hex`, `expect.trap` (`null` or a `TC_RE_*`
code), `expect.exit` and `expect.termination` (`normal`/`trap`).
`run.stdin_hex` supplies exact stdin bytes. The runner executes `tc-vm` with
`--profile=w32` for `w32/` and `--profile=aarch64-linux-user` for `w64/`, then
compares stdout bytes, trap, exit and termination.

### Observation goldens

Use `kind: observe` under `w64/` with `tool: tc-aot`. The runner invokes
`tc-aot --static-only --stats` with an explicit stats path and compares exact
stdout, stderr, exit status and stats bytes. Expectations derive from the frozen
0.0.47 toolchain §§5.1/5.2.1/5.5 and the language clauses that determine the
finalized IR.

## Authoring and review rules

1. **`spec` is mandatory.** Cite the exact standard or frozen toolchain sections,
   including §12.5.1 when a diagnostic position is involved.
2. **`derivation` is a computation.** Show token order, field widths/padding/W,
   first-diagnostic ordering or the §11 output algorithm.
3. **Independent review is mandatory.** Every new or modified golden needs a
   reviewer other than the author, `review.status: approved` and a date. The
   review record lives in [review-record.md](review-record.md).
4. **Never backfill from implementation output.** Differential agreement is not a
   specification golden. Investigate and review disagreements explicitly.
5. **Uncovered is explicit.** A missing golden is a coverage gap, never an
   implicit pass.

## Validation

The validator recursively rejects missing/unknown fields, duplicate keys or ids,
unapproved/placeholder reviews, malformed dates, invalid code/stage names,
source/profile/kind violations and diagnostic goldens without exactly-one
stage/code/primary/diagnostics data. For the repository tree it also cross-checks
reviewer/status/date and independence metadata in `review-record.md`.

- Exit code 1 means the golden library is not usable.
- `selftest.py` exercises positive and negative validator paths.
- `run.py` is the L4 execution gate for `kind: run` and `kind: observe`; W=32 and
  W=64 libraries are executed separately.

## Samples

`common/lex_syntax_comment_slash.golden.yaml` is a lexical `TC_CE_SYNTAX` sample
derived from standard §2.1/§2.2/§12.3/§12.5.1, with the primary position at 2:30.

| ID | File | Expectation |
| --- | --- | --- |
| `TC-LEX-GOLD-0001` | `common/lex_non_ascii_column.golden.yaml` | LEX `TC_CE_SYNTAX` at 2:30 (Unicode scalar column) |
| `TC-LEX-GOLD-0002` | `common/lex_literal_lex_range_negative.golden.yaml` | LEX `TC_CE_LITERAL_LEX_RANGE` at `-`, 2:28 |
| `TC-SYN-GOLD-0001` | `common/syn_missing_end_earliest.golden.yaml` | SYN `TC_CE_MISSING_END` at the earliest opener, 2:1 |
| `TC-SYN-GOLD-0002` | `common/syn_module_layer.golden.yaml` | SYN `TC_CE_MODULE_LAYER` at the construct first token, 3:1 |
| `TC-SYN-GOLD-0003` | `common/syn_discard_field.golden.yaml` | SYN `TC_CE_SYNTAX` at DISCARD `_`, 3:14 |
| `TC-SYN-GOLD-0004` | `common/syn_var_missing_init.golden.yaml` | SYN `TC_CE_VAR_MISSING_INIT` at the identifier, 2:19 |
| `TC-SYN-GOLD-0005` | `common/syn_program_mode_self.golden.yaml` | SYN `TC_CE_PROGRAM_MODE_MISUSE` at `Self`, 2:1 |

The runtime set contains eleven `kind: run` goldens: eight under `w64/` and three
under `w32/`. Additional conventions are exercised by the unit and conformance
suites: `MODULE_LAYER` points at the construct first token including `#lib`,
multiple unclosed openers report one `MISSING_END` at the earliest opener,
`TC_CE_SYNTAX` cases assert the concrete LEX or SYN stage, and Unicode-scalar
column counting is tested where scalar and byte columns diverge.

## References

- [0.0.46 test plan](../../docs/plans/TC开发测试计划-0.0.46.md)
- [0.0.46 language standard](../../docs/standards/TC语言及编译器标准-0.0.46.md)
- [Traceability](../traceability/README.md)
- [Testing guide](../README.md)
